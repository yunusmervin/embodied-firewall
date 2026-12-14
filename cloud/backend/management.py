"""Persistent device, public certificate, policy and audit management."""

import asyncio
import json
import os
import sqlite3
import time
from uuid import uuid4
from datetime import datetime, timezone
from pathlib import Path

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.x509.oid import ExtendedKeyUsageOID

from fastapi import HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from cloud.backend.ota_demo import OtaScenario, run_scenario
from gateway.identity.registry import Registry, subject_dns
from gateway.policy.rules import Policies
from protocols.efw import fields, unique_fields, valid_id

FRONTEND = Path(__file__).resolve().parents[1] / "frontend"
SCHEMA = """
CREATE TABLE IF NOT EXISTS inventory (
    id TEXT PRIMARY KEY, label TEXT NOT NULL, enabled INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS certificates (
    device TEXT NOT NULL, fingerprint TEXT PRIMARY KEY, begins TEXT NOT NULL, expires TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('active','staged','revoked','superseded'))
);
CREATE UNIQUE INDEX IF NOT EXISTS active_certificate ON certificates(device) WHERE status='active';
CREATE TABLE IF NOT EXISTS policies (
    version INTEGER PRIMARY KEY, document TEXT NOT NULL, applied INTEGER NOT NULL, rolled_from INTEGER
);
CREATE TABLE IF NOT EXISTS audit (
    seq INTEGER PRIMARY KEY, stamp TEXT NOT NULL, event TEXT NOT NULL, body TEXT NOT NULL
);
"""


def timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Management:
    def __init__(self, path, ca_file):
        self.store = Registry(path)
        self.store.initialize()
        self.ca = x509.load_pem_x509_certificate(Path(ca_file).read_bytes())
        self.lock = asyncio.Lock()
        with self.store.connection() as db:
            db.executescript(SCHEMA)

    def record(self, event, **fields):
        with self.store.connection() as db:
            db.execute("INSERT INTO audit(stamp,event,body) VALUES (?,?,?)",
                       (timestamp(), event, json.dumps(fields, ensure_ascii=False)))
            db.execute("DELETE FROM audit WHERE seq <= (SELECT max(seq) - 10000 FROM audit)")

    def audit(self):
        with self.store.connection() as db:
            rows = db.execute("SELECT seq,stamp,event,body FROM audit ORDER BY seq DESC LIMIT 80").fetchall()
        return [{"seq": seq, "timestamp": stamp, "event": event, **json.loads(data)} for seq, stamp, event, data in rows]

    def register(self, device_id, label):
        if not valid_id(device_id) or not isinstance(label, str) or not 1 <= len(label.strip()) <= 80:
            raise ValueError("invalid device ID or label")
        with self.store.connection() as db:
            db.execute("INSERT INTO inventory VALUES (?,?,1)", (device_id, label.strip()))

    def enabled(self, device_id):
        with self.store.connection() as db:
            row = db.execute("SELECT enabled FROM inventory WHERE id=?", (device_id,)).fetchone()
            return bool(row and row[0])

    def set_enabled(self, device_id, enabled):
        with self.store.connection() as db:
            result = db.execute("UPDATE inventory SET enabled=? WHERE id=?", (int(enabled), device_id))
            if result.rowcount != 1:
                raise KeyError(device_id)

    def inventory(self, center):
        with self.store.connection() as db:
            rows = db.execute("SELECT id,label,enabled FROM inventory ORDER BY id").fetchall()
        age = None if center.last_state_at is None else max(0, datetime.now(timezone.utc).timestamp() - center.last_state_at)
        return [
            {"id": device_id, "label": label, "enabled": bool(enabled),
             "online": bool(device_id == center.robot_id and center.online),
             "managed": device_id == center.robot_id,
             "state": center.snapshot if device_id == center.robot_id and age is not None and age < 3 else None}
            for device_id, label, enabled in rows
        ]

    def stage_certificate(self, device_id, pem):
        if not valid_id(device_id):
            raise ValueError("invalid device ID")
        cert = x509.load_pem_x509_certificate(pem.encode("ascii"))
        try:
            cert.verify_directly_issued_by(self.ca)
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            purposes = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
            constraints = cert.extensions.get_extension_for_class(x509.BasicConstraints).value
        except (InvalidSignature, x509.ExtensionNotFound, TypeError) as error:
            raise ValueError("untrusted certificate") from error
        now = datetime.now(timezone.utc)
        if (constraints.ca or ExtendedKeyUsageOID.CLIENT_AUTH not in purposes
                or subject_dns("robot", device_id) not in san.get_values_for_type(x509.DNSName)
                or not cert.not_valid_before_utc <= now < cert.not_valid_after_utc):
            raise ValueError("certificate does not authorize this device")
        fingerprint = cert.fingerprint(hashes.SHA256()).hex()
        with self.store.connection() as db:
            if not db.execute("SELECT 1 FROM inventory WHERE id=?", (device_id,)).fetchone():
                raise KeyError(device_id)
            db.execute("INSERT INTO certificates VALUES (?,?,?,?,?)",
                       (device_id, fingerprint, cert.not_valid_before_utc.isoformat(),
                        cert.not_valid_after_utc.isoformat(), "staged"))
        return fingerprint

    def certificates(self):
        with self.store.connection() as db:
            rows = db.execute("SELECT device,fingerprint,begins,expires,status FROM certificates ORDER BY rowid DESC").fetchall()
        return [{"device_id": device, "fingerprint": fp, "not_before": begins, "not_after": expires,
                 "status": status, "expired": expires <= timestamp()}
                for device, fp, begins, expires, status in rows]

    def find_certificate(self, device_id, status, fingerprint=None):
        for cert in self.certificates():
            if cert["device_id"] == device_id and cert["status"] == status:
                if fingerprint is None or cert["fingerprint"] == fingerprint:
                    return cert
        raise KeyError(device_id)

    def activate(self, device_id, fingerprint):
        with self.store.connection() as db:
            db.execute("UPDATE certificates SET status='superseded' WHERE device=? AND status='active'", (device_id,))
            result = db.execute("UPDATE certificates SET status='active' WHERE device=? AND fingerprint=? AND status='staged'",
                                (device_id, fingerprint))
            if result.rowcount != 1:
                raise ValueError("certificate must be staged")

    def revoke(self, device_id, fingerprint):
        with self.store.connection() as db:
            db.execute("UPDATE certificates SET status='revoked' WHERE device=? AND fingerprint=?", (device_id, fingerprint))
            db.execute("UPDATE inventory SET enabled=0 WHERE id=?", (device_id,))

    def bootstrap(self, device_id, cert_path):
        try:
            self.register(device_id, "Unitree Go2 真机" if device_id == "go2-real" else "Unitree Go2 仿真")
        except sqlite3.IntegrityError:
            pass
        if cert_path and not any(cert["device_id"] == device_id for cert in self.certificates()):
            fingerprint = self.stage_certificate(device_id, cert_path.read_text())
            self.activate(device_id, fingerprint)

    def bootstrap_policy(self, path):
        """Record the exact policy shipped to the gateway in a lab run."""
        document = json.loads(Path(path).read_text())
        Policies.parse(json.dumps(document))
        with self.store.connection() as db:
            previous = db.execute("SELECT document FROM policies WHERE version=?", (document["version"],)).fetchone()
            if previous is not None:
                if json.loads(previous[0]) != document:
                    raise ValueError("baseline policy conflicts with existing version")
                return
            if db.execute("SELECT 1 FROM policies LIMIT 1").fetchone():
                raise ValueError("cannot seed baseline into an existing policy history")
            db.execute("INSERT INTO policies VALUES (?,?,1,NULL)",
                       (document["version"], json.dumps(document, separators=(",", ":"))))

    def draft(self, rules, *, minimum=0, rolled_from=None):
        with self.store.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            previous = db.execute("SELECT coalesce(max(version),0) FROM policies").fetchone()[0]
            document = {"version": max(previous, minimum) + 1, "rules": rules}
            data = json.dumps(document, separators=(",", ":"), allow_nan=False)
            if len(data.encode()) > 5500:
                raise ValueError("policy too large")
            Policies.parse(data)
            db.execute("INSERT INTO policies VALUES (?,?,0,?)", (document["version"], data, rolled_from))
        return document

    def policy(self, version, *, applied=False):
        with self.store.connection() as db:
            row = db.execute("SELECT document,applied FROM policies WHERE version=?", (version,)).fetchone()
        if row is None or (applied and not row[1]):
            raise KeyError(version)
        return json.loads(row[0])

    def policy_history(self):
        with self.store.connection() as db:
            rows = db.execute("SELECT document,applied,rolled_from FROM policies ORDER BY version DESC LIMIT 30").fetchall()
        return [{**json.loads(data), "acknowledged": bool(applied), "rolled_from": previous}
                for data, applied, previous in rows]

    def mark_policy(self, version):
        with self.store.connection() as db:
            db.execute("UPDATE policies SET applied=1 WHERE version=?", (version,))


async def body(request, expected):
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 7500:
            raise HTTPException(413, "请求体过大")
        raw.extend(chunk)
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique_fields)
    if not fields(value, expected):
        raise ValueError("invalid request fields")
    return value


def attach(app, center, management, authenticate, *, demo_rotation=None, rviz_frame=None, go2_camera_frame=None, go2_posture=False, go2_motion=False, security_lab=False):
    if security_lab and center.robot_id != "go2-real":
        from cloud.backend.security_lab import attach_lab
        attach_lab(app, management, authenticate, center=center)
    from cloud.backend.geofence_proxy import attach_geofence
    attach_geofence(app, authenticate)
    async def action(payload):
        response = await center.manage(payload)
        if not response.payload["ok"]:
            raise HTTPException(409, f"网关未确认：{response.payload['error']}")
        return response.payload["management"], response.request_id

    def configured(device_id):
        if device_id != center.robot_id:
            raise HTTPException(409, "此设备尚未配置网关路由")

    async def write_device(device_id, cert, enabled):
        configured(device_id)
        result, request_id = await action({"action": "device", "fingerprint": cert["fingerprint"], "enabled": enabled})
        if result["fingerprint"] != cert["fingerprint"] or result["enabled"] != enabled:
            raise HTTPException(502, "网关设备回执与请求不符")
        return request_id

    async def push_policy(document):
        result, request_id = await action({"action": "policy", "policy": document})
        if result["policy_version"] != document["version"]:
            raise HTTPException(502, "网关策略版本回执不一致")
        management.mark_policy(document["version"])
        management.record("policy_applied", version=document["version"], request_id=request_id)
        return {"version": document["version"], "request_id": request_id}

    @app.exception_handler(ValueError)
    @app.exception_handler(RecursionError)
    async def bad_input(_request, _error):
        return JSONResponse(status_code=422, content={"detail": "输入不符合格式或证书校验失败"})

    @app.exception_handler(KeyError)
    async def missing(_request, _error):
        return JSONResponse(status_code=404, content={"detail": "找不到设备、证书或版本"})

    @app.exception_handler(sqlite3.IntegrityError)
    async def conflict(_request, _error):
        return JSONResponse(status_code=409, content={"detail": "设备或证书已存在"})

    @app.get("/", include_in_schema=False)
    def dashboard_page():
        return FileResponse(FRONTEND / "index.html", headers={
            "Content-Security-Policy": "default-src 'self'; img-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'",
            "Cache-Control": "no-store",
        })

    app.mount("/static", StaticFiles(directory=FRONTEND / "assets"), name="dashboard-static")

    if rviz_frame is not None:
        @app.get("/api/demo/rviz-frame")
        def simulation_frame(request: Request):
            authenticate(request)
            try:
                if time.time() - rviz_frame.stat().st_mtime > 3:
                    raise HTTPException(503, "等待 RViz 实时画面")
                frame = rviz_frame.read_bytes()
            except FileNotFoundError as error:
                raise HTTPException(503, "等待 RViz 实时画面") from error
            return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    if go2_camera_frame is not None:
        @app.get("/api/go2/camera-frame")
        def go2_live_frame(request: Request):
            authenticate(request)
            try:
                with go2_camera_frame.open("rb") as stream:
                    if time.time() - os.fstat(stream.fileno()).st_mtime > 3:
                        raise HTTPException(503, "真狗摄像头画面超时")
                    frame = stream.read(2_000_001)
            except OSError as error:
                raise HTTPException(503, "等待真狗摄像头画面") from error
            if len(frame) > 2_000_000 or not frame.startswith(b"\xff\xd8") or not frame.endswith(b"\xff\xd9"):
                raise HTTPException(503, "真狗摄像头帧不可用")
            return Response(frame, media_type="image/jpeg", headers={"Cache-Control": "no-store"})

    @app.post("/api/demo/ota/{scenario}")
    def ota_demo(scenario: OtaScenario, request: Request):
        authenticate(request, admin=True)
        result = run_scenario(scenario)
        request_id = uuid4().hex
        management.record("ota_validation", request_id=request_id, **result)
        return {"request_id": request_id, **result}

    @app.get("/api/dashboard")
    async def dashboard(request: Request):
        admin = authenticate(request)
        if center.link and center.management_view is None and not center.pending and not management.lock.locked():
            async with management.lock:
                await center.manage({"action": "describe"})
        onboard = center.robot_id == "go2-real"
        fresh = center.last_state_at is not None and time.time() - center.last_state_at < 3
        diagnostic = center.onboard_status if onboard and center.link else None
        if onboard and center.link and diagnostic is None:
            diagnostic = "online" if center.online else "jetson_unreachable"
        return {"admin": admin, "security_lab": security_lab and not onboard, "mode": "onboard" if onboard else "simulation",
                "onboard_link": "authenticated" if diagnostic in ("online", "sdk_unavailable", "controller_unavailable") else None,
                "onboard_diagnostic": diagnostic, "go2_posture": bool(onboard and admin and go2_posture),
                "go2_motion": bool(onboard and admin and go2_motion),
                "controller": "online" if onboard and center.online and fresh else None,
                "rviz_stream": rviz_frame is not None, "go2_camera": go2_camera_frame is not None, "demo_certificate": demo_rotation[1] if demo_rotation and admin else None, "devices": management.inventory(center), "certificates": management.certificates(),
                "policy_history": management.policy_history(), "events": management.audit(),
                "gateway": {"id": center.gateway_id, "online": center.link is not None,
                            "local": center.gateway_ip in ("127.0.0.1", "::1"),
                            "session": center.metrics.snapshot(center.link),
                            "tls": center.gateway_tls(), "robot_tls": center.robot_tls,
                            "confirmed": center.management_view}}

    @app.post("/api/devices", status_code=201)
    async def register(request: Request):
        authenticate(request, admin=True)
        data = await body(request, ("id", "label"))
        management.register(data["id"], data["label"])
        management.record("device_registered", device_id=data["id"])
        return {"id": data["id"]}

    @app.post("/api/devices/{device_id}/enabled")
    async def enable(device_id: str, request: Request):
        authenticate(request, admin=True)
        data = await body(request, ("enabled",))
        if type(data["enabled"]) is not bool:
            raise ValueError("enabled requires a boolean")
        async with management.lock:
            try:
                cert = management.find_certificate(device_id, "active")
            except KeyError as error:
                if data["enabled"] and device_id == center.robot_id:
                    raise HTTPException(409, "设备无生效证书，请先导入并激活新证书") from error
                raise
            if data["enabled"] and cert["expired"]:
                raise ValueError("expired certificate")
            request_id = await write_device(device_id, cert, data["enabled"])
            management.set_enabled(device_id, data["enabled"])
            management.record("device_configured", device_id=device_id, enabled=data["enabled"], request_id=request_id)
        return {"enabled": data["enabled"], "request_id": request_id}

    @app.post("/api/devices/{device_id}/certificates", status_code=201)
    async def stage_certificate(device_id: str, request: Request):
        authenticate(request, admin=True)
        data = await body(request, ("pem",))
        if not isinstance(data["pem"], str) or not data["pem"].startswith("-----BEGIN CERTIFICATE-----"):
            raise ValueError("public certificate required")
        async with management.lock:
            fp = management.stage_certificate(device_id, data["pem"])
            management.record("certificate_staged", device_id=device_id, fingerprint=fp)
        return {"fingerprint": fp}

    @app.post("/api/devices/{device_id}/certificates/{fingerprint}/activate")
    async def activate_certificate(device_id: str, fingerprint: str, request: Request):
        authenticate(request, admin=True)
        async with management.lock:
            cert = management.find_certificate(device_id, "staged", fingerprint)
            if cert["expired"]:
                raise ValueError("expired certificate")
            request_id = await write_device(device_id, cert, management.enabled(device_id))
            management.activate(device_id, fingerprint)
            management.record("certificate_activated", device_id=device_id, fingerprint=fingerprint, request_id=request_id)
        return {"request_id": request_id}

    @app.post("/api/devices/{device_id}/certificates/{fingerprint}/revoke")
    async def revoke_certificate(device_id: str, fingerprint: str, request: Request):
        authenticate(request, admin=True)
        async with management.lock:
            cert = management.find_certificate(device_id, "active", fingerprint)
            request_id = await write_device(device_id, cert, False)
            management.revoke(device_id, fingerprint)
            management.record("certificate_revoked", device_id=device_id, fingerprint=fingerprint, request_id=request_id)
        return {"request_id": request_id}

    if demo_rotation is not None:
        rotation_dir, staged_fingerprint = demo_rotation

        @app.post("/api/demo/robot-certificate/switch")
        async def switch_demo_certificate(request: Request):
            authenticate(request, admin=True)
            async with management.lock:
                cert = management.find_certificate(center.robot_id, "active", staged_fingerprint)
                if cert["expired"]:
                    raise HTTPException(409, "预置证书已过期")
                if not management.enabled(center.robot_id):
                    request_id = await write_device(center.robot_id, cert, True)
                    management.set_enabled(center.robot_id, True)
                    management.record("device_configured", device_id=center.robot_id,
                                      enabled=True, request_id=request_id)
                marker = rotation_dir / "switch"
                if not marker.exists():
                    marker.touch()
                for _ in range(100):
                    if (center.online and center.robot_tls == "TLSv1.3"
                            and center.last_state_at and center.last_state_at >= marker.stat().st_mtime):
                        result = await center.issue({"action": "status"})
                        return {"request_id": result.request_id, **result.payload}
                    await asyncio.sleep(.1)
                raise HTTPException(504, "等待仿真端重新认证超时，请检查链路后重试")

    @app.post("/api/policies", status_code=201)
    async def draft(request: Request):
        authenticate(request, admin=True)
        data = await body(request, ("rules",))
        async with management.lock:
            view, _ = await action({"action": "describe"})
            document = management.draft(data["rules"], minimum=view["policy_version"])
            management.record("policy_drafted", version=document["version"])
        return document

    @app.post("/api/policies/{version}/apply")
    async def apply(version: int, request: Request):
        authenticate(request, admin=True)
        async with management.lock:
            return await push_policy(management.policy(version))

    @app.post("/api/policies/{version}/rollback")
    async def rollback(version: int, request: Request):
        authenticate(request, admin=True)
        async with management.lock:
            previous = management.policy(version, applied=True)
            view, _ = await action({"action": "describe"})
            document = management.draft(previous["rules"], minimum=view["policy_version"], rolled_from=version)
            return await push_policy(document)
