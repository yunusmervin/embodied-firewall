"""DEMO_PROXY orchestration. Only server-configured destinations, no firmware writes."""
import hmac
import http.client
import json
import logging
import os
import socket
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from fastapi import HTTPException, Request
from cloud.backend.demo_hub import Hub, register
from deployment.demo_nodes import Nodes
from gateway.ota_guard import valid_policy

NETWORK = (OSError, http.client.HTTPException, ValueError)
LOG = logging.getLogger(__name__)


class Demo:
    def __init__(self, directory, board, jetson=None, trusted=False, monitor_args=(), head_path=None):
        if head_path and not (jetson and trusted):
            raise ValueError("upstream requires verified Jetson and trusted session")
        directory = Path(directory)
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.hub = Hub(directory / "events.sqlite")
        self.db = sqlite3.connect(directory / "policies.sqlite", check_same_thread=False)
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS revisions(version INTEGER PRIMARY KEY, body TEXT, status TEXT);
            CREATE TABLE IF NOT EXISTS transitions(version INTEGER,status TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP);
            UPDATE revisions SET status='failed' WHERE status IN ('sent','received');
            UPDATE revisions SET status='published' WHERE status='active';
        """)
        self.lock = threading.RLock()
        self.deploying = threading.Lock()
        self.run = uuid4().hex
        self.last_seen = 0
        self.trusted = trusted
        self.nodes = Nodes(self.receive, board, jetson, monitor_args, head_path)

    def close(self):
        self.nodes.close()
        self.hub.close()
        self.db.close()

    def receive(self, source, raw):
        if source == "jetson":
            raw = {k: raw[k] for k in ("details", "timestamp", "event_id", "result") if k in raw}
            raw["event_type"] = "telemetry"
        raw["demo_run_id"] = raw.get("demo_run_id") or self.run
        try:
            self.hub.ingest(source, raw)
        except (ValueError, TypeError, sqlite3.Error):
            LOG.warning("Rejected %s event", source)
            return
        if source == "jetson":
            self.last_seen = time.monotonic()
        if source == "guard" and raw.get("event_type") == "policy" and raw.get("result") == "received":
            with self.lock:
                version = raw["policy_version"]
                if self.db.execute("SELECT 1 FROM revisions WHERE version=? AND status='sent'", (version,)).fetchone():
                    self.transition(version, "received")

    def behavior(self, fields):
        if fields.get("device_id") != "go2-real":
            return
        reason = fields.get("reason")
        result = "success" if fields.get("ok") else "denied" if reason == "denied" else "failed"
        if reason in ("timeout", "offline", "disconnected", "unavailable", "busy"):
            result = "unknown"
        self.receive("behavior", dict(event_type="behavior", action=fields["action"],
                                      request_id=fields["request_id"], result=result))

    def transition(self, version, status):
        with self.db:
            if status == "active":
                self.db.execute("UPDATE revisions SET status='published' WHERE status='active' AND version!=?", (version,))
            self.db.execute("UPDATE revisions SET status=? WHERE version=?", (status, version))
            self.db.execute("INSERT INTO transitions(version,status) VALUES(?,?)", (version,status))

    def state(self):
        nodes = self.nodes
        port = nodes.port
        try:
            code, health = nodes.call("health")
            online = code == 200 and port == nodes.port
        except NETWORK:
            online, health = False, {}
        policy = health.get("policy") if online and health.get("status") == "active" else None
        with self.lock:
            rows = []
            for body, status in self.db.execute("SELECT body,status FROM revisions ORDER BY version DESC"):
                doc = json.loads(body)
                if status == "active" and doc != policy:
                    status = "published"
                rows.append(dict(policy=doc,status=status))
        return dict(guard_online=online, monitor_online=bool(self.last_seen and time.monotonic()-self.last_seen < 10),
                    endpoint=f"{nodes.board}:{port}" if online else None, jetson_ip=nodes.jetson,
                    isolated=not nodes.jetson, trusted=self.trusted or not nodes.jetson, controller_url=None,
                    policy=policy, policies=rows, demo_run_id=self.run, health=health, deployment_mode="DEMO_PROXY")

    def change(self, operation, doc):
        if not isinstance(doc, dict) or not valid_policy(doc):
            raise HTTPException(422, "仅支持固定 OTA 预检策略")
        version = doc["policy_version"]
        with self.deploying:
            with self.lock:
                row = self.db.execute("SELECT body,status FROM revisions WHERE version=?", (version,)).fetchone()
                if operation == "save":
                    latest = self.db.execute("SELECT coalesce(max(version),0) FROM revisions").fetchone()[0]
                    if version <= latest:
                        raise HTTPException(409, "需要新版本")
                    self.db.execute("INSERT INTO revisions VALUES(?,?,'draft')",(version,json.dumps(doc)))
                    self.transition(version,"draft")
                    return {"status":"draft"}
                if not row or json.loads(row[0]) != doc:
                    raise HTTPException(409, "未找到对应草稿")
                if operation == "publish" and row[1] == "draft":
                    self.transition(version,"published")
                    return {"status":"published"}
                if operation != "deploy" or row[1] not in ("published","failed","active"):
                    raise HTTPException(409, "请先发布")
                if self.nodes.jetson and not self.trusted:
                    raise HTTPException(409, "需要先确认设备恢复可信状态")
                if version < self.db.execute("SELECT coalesce(max(version),0) FROM transitions WHERE status='active'").fetchone()[0]:
                    raise HTTPException(409, "不能下发旧版本，请另存新版本")
                self.transition(version,"sent")
            try:
                code, receipt = self.nodes.call("policy",doc)
                if code != 200 or receipt.get("status") != "active" or receipt.get("policy") != doc:
                    raise ValueError("not applied")
                with self.lock:
                    if self.db.execute("SELECT status FROM revisions WHERE version=?", (version,)).fetchone()[0] == "sent":
                        self.transition(version,"received")
                if self.state()["policy"] != doc:
                    raise ValueError("health readback mismatch")
            except NETWORK:
                with self.lock:
                    self.transition(version,"failed")
                raise HTTPException(502,"Guard 生效确认失败") from None
            with self.lock:
                self.transition(version,"active")
            return receipt

    def check(self, kind):
        if kind == "new_run":
            self.run = uuid4().hex
            return {"demo_run_id": self.run}
        body = dict(demo_run_id=self.run, request_id=uuid4().hex)
        if kind == "direct":
            if not self.nodes.jetson:
                raise HTTPException(409, "未配置 Jetson")
            try:
                with socket.create_connection((self.nodes.jetson,80),timeout=2):
                    result = "reachable"
            except OSError:
                result = "unreachable"
            return self.hub.ingest("reporter",dict(body, count=1, result=result, data_mode="live",
                access_path="direct", timestamp=datetime.now(timezone.utc).isoformat(), evidence_source="tcp-connect"))
        identities = {"anonymous":"anonymous", "unauthorized":"ota-test", "authorized":"ota-admin"}
        if not isinstance(kind,str) or kind not in identities:
            raise HTTPException(422, "未知预检类型")
        if self.nodes.jetson and not self.trusted:
            raise HTTPException(409, "未确认设备可信状态")
        try:
            # Rejection checks exercise the actual upstream-capable handler when configured.
            action = "probe" if self.nodes.head_path and kind != "authorized" else "precheck"
            _, response = self.nodes.call(action,body,identities[kind])
        except NETWORK:
            raise HTTPException(503, "Guard 未响应") from None
        if response.get("request_id") != body["request_id"]:
            raise HTTPException(502,"请求回执不匹配")
        return response


def attach_demo(app, demo, authenticate, reporter_token):
    def authorize(request, role):
        if role == "reporter":
            auth = request.headers.get("authorization","").encode()
            if not reporter_token or not hmac.compare_digest(auth, b"Bearer " + reporter_token):
                raise HTTPException(403,"reporter required")
        else:
            authenticate(request, admin=role=="admin")

    register(app,demo.hub,authorize)

    @app.get("/api/demo/state")
    def state(request: Request):
        authorize(request,"viewer")
        return demo.state()

    @app.post("/api/demo/policy")
    def policy(request: Request, body: dict):
        authorize(request,"admin")
        return demo.change(body.get("operation"),body.get("policy"))

    @app.post("/api/demo/check")
    def check(request: Request, body: dict):
        authorize(request,"admin")
        return demo.check(body.get("kind"))


def configured_demo():
    options = []
    for key in ("access-log","audit-log","service-name","status-tool","interface"):
        value = os.getenv("EFW_MONITOR_" + key.upper().replace("-","_"))
        if value:
            options.extend(["--" + key, value])
    return Demo(os.getenv("EFW_DEMO_DIR",".run/ota-demo"), os.getenv("EFW_RK_HOST","192.168.0.49"),
                os.getenv("EFW_DEMO_JETSON_IP"), os.getenv("EFW_DEMO_TRUSTED")=="1", options,
                os.getenv("EFW_OTA_HEAD_PATH"))
