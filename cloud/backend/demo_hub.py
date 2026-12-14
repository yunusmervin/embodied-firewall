"""Authenticated DEMO_PROXY event intake, persistent timeline and live metrics."""

import asyncio
import hashlib
import json
import math
import re
import sqlite3
import threading
from collections import Counter
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import HTTPException, Request
from fastapi.responses import StreamingResponse

from protocols.efw import unique_fields

MAX_BODY = 16384
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
SOURCES = {
    "guard": ("guard", "rk3588", "authenticated_gateway"),
    "jetson": ("monitor", "jetson", "auxiliary_untrusted"),
    "reporter": ("direct", "test-reporter", "reported"),
    "behavior": ("onboard", "control-service", "authenticated_feedback"),
}
REPORT_FIELDS = {
    "demo_run_id", "event_id", "request_id", "timestamp", "device_id", "access_path", "count",
    "data_mode", "event_type", "result", "evidence_ref", "root_evidence_ref", "behavior_impact",
    "evidence_source", "duration_ms",
}
REPORT_RESULTS = {
    "reachable", "unreachable", "exposed", "denied", "allowed", "failed", "success",
    "unknown", "root_confirmed",
}
TELEMETRY = {
    "ota_listening", "ota_service", "wifi", "ethernet", "cpu_percent", "memory_percent",
    "behavior", "connections", "system_events", "access_count", "ip", "network_bytes",
    "task", "uptime",
}


def check(condition, field):
    if not condition:
        raise ValueError("invalid " + field)


def identifier(value, field):
    check(isinstance(value, str) and IDENTIFIER.fullmatch(value), field)
    return value


def short(value):
    check(isinstance(value, str) and 0 < len(value) <= 160 and value.isprintable(), "text")
    check(not re.search(r"password|secret|bearer\s|private key|token[=:]|密码|私钥|口令", value, re.I), "sensitive text")
    return value


def timestamp(value):
    check(isinstance(value, str) and len(value) <= 40, "timestamp")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    check(stamp.tzinfo is not None, "timestamp requires timezone")
    return stamp.astimezone(timezone.utc).isoformat()


def validate_report(raw):
    """Narrow import format. Do not accept raw output, embedded credentials or evidence files."""
    check(isinstance(raw, dict) and raw.keys() <= REPORT_FIELDS, "test report fields")
    check(raw.get("event_type", "test") == "test", "event_type")
    check(raw.get("access_path") in ("direct", "guard"), "access_path")
    check(raw.get("data_mode") in ("live", "history", "replay"), "data_mode")
    check(isinstance(raw.get("result"), str) and raw["result"] in REPORT_RESULTS, "result")
    check(type(raw.get("count")) is int and 1 <= raw["count"] <= 1000000, "count")
    for field in ("demo_run_id", "request_id"):
        identifier(raw.get(field), field)
    timestamp(raw.get("timestamp"))
    if raw["data_mode"] != "live":
        check(raw.get("evidence_ref"), "evidence_ref")
    if raw["result"] == "root_confirmed":
        check(raw.get("root_evidence_ref"), "independent root evidence required")
    else:
        check(not raw.get("root_evidence_ref"), "unexpected root evidence")
    for field in ("evidence_ref", "root_evidence_ref", "evidence_source"):
        if raw.get(field) is not None:
            identifier(raw[field], field)
    if "duration_ms" in raw:
        duration = raw["duration_ms"]
        check(type(duration) in (float, int) and 0 <= duration <= 3600000, "duration_ms")
    if raw.get("behavior_impact") is not None:
        short(raw["behavior_impact"])


def normalize(source, raw):
    check(source in SOURCES and isinstance(raw, dict), "event source")
    check(len(json.dumps(raw, allow_nan=False).encode()) <= MAX_BODY, "event size")
    path, origin, trust = SOURCES[source]
    if source == "reporter":
        validate_report(raw)
        path = raw["access_path"]
        origin = raw.get("evidence_source") or origin
    run = identifier(raw.get("demo_run_id") or ("unassigned" if source != "reporter" else None), "demo_run_id")
    mode = raw.get("data_mode", "live")
    check(mode in ("live", "history", "replay"), "data_mode")
    check(raw.get("device_id", "go2-real") == "go2-real", "device_id")
    event_type = identifier(raw.get("event_type", {"jetson": "telemetry", "reporter": "test"}.get(source, source)), "event_type")
    request = identifier(raw.get("request_id") or raw.get("event_id") or uuid4().hex, "request_id")
    received = datetime.now(timezone.utc).isoformat()
    key = (source, run, mode, path, event_type, request)
    event_id = identifier(raw.get("event_id") or hashlib.sha256(json.dumps(key).encode()).hexdigest(), "event_id")
    event = dict(event_id=event_id, demo_run_id=run, request_id=request,
                 timestamp=timestamp(raw.get("timestamp", received)), received_at=received,
                 source=source, device_id="go2-real", deployment_mode="DEMO_PROXY",
                 protection_state={"direct": "bypass", "guard": "via_guard", "monitor": "observed",
                                   "onboard": "via_gateway"}[path],
                 access_path=path, event_type=event_type, policy_id=None, policy_version=None,
                 action=short(raw.get("action") or event_type), forwarded=None,
                 result=short(raw.get("result") or "unknown"), evidence_source=origin,
                 evidence_trust_level=trust, data_mode=mode)
    if source == "reporter":
        if "duration_ms" in raw:
            event["duration_ms"] = raw["duration_ms"]
        for field in ("count", "evidence_ref", "root_evidence_ref", "behavior_impact"):
            event[field] = raw.get(field)
    if source == "guard":
        if raw.get("policy_id"):
            event["policy_id"] = identifier(raw["policy_id"], "policy_id")
        if raw.get("policy_version") is not None:
            check(type(raw["policy_version"]) is int and raw["policy_version"] >= 0, "policy_version")
            event["policy_version"] = raw["policy_version"]
        if raw.get("latency_ms") is not None:
            latency = raw["latency_ms"]
            check(type(latency) in (int, float) and 0 <= latency <= 3600000, "latency_ms")
            event["latency_ms"] = latency
        if raw.get("forwarded") is not None:
            check(type(raw["forwarded"]) is bool, "forwarded")
            event["forwarded"] = raw["forwarded"]
        if "upstream_status" in raw:
            check(type(raw["upstream_status"]) is int and 100 <= raw["upstream_status"] <= 599, "status")
            event["upstream_status"] = raw["upstream_status"]
        for field in ("reason", "identity"):
            if raw.get(field):
                event[field] = short(raw[field])
    if source == "jetson":
        details = raw.get("details", raw)
        check(isinstance(details, dict), "details")
        event["details"] = {}
        for key in TELEMETRY.intersection(details):
            value = details[key]
            if value is not None:
                if key == "ota_listening":
                    check(type(value) is bool, key)
                elif key in {"wifi", "ethernet", "ota_service", "behavior", "task", "ip"}:
                    value = short(value)
                else:
                    check(type(value) in (int, float) and value >= 0, key)
                    if key.endswith("_percent"):
                        check(value <= 100, key)
            event["details"][key] = value
    return event


def metrics(events):
    """Live only. A report of a request is not another gateway decision."""
    decisions = [e for e in events if e["source"] == "guard" and e["event_type"] == "decision"
                 and e["action"] in ("precheck", "probe")
                 and e.get("reason") not in ("invalid_request", "request_timeout")]
    reporters = [e for e in events if e["source"] == "reporter"]
    direct = sum(e["count"] for e in reporters if e["access_path"] == "direct")
    guard_reports = sum(e["count"] for e in reporters if e["access_path"] == "guard")
    # Each guard decision is one proxy-path request. Corroborating reports share its
    # request ID. Keep their declared test volume separate from observed traffic.
    observed_ids = {e["request_id"] for e in decisions}
    via_guard = len(decisions) + sum(e["count"] for e in reporters
                                     if e["access_path"] == "guard" and e["request_id"] not in observed_ids)
    unauthorized = [e for e in decisions if e["result"] == "denied" and e["policy_version"]
                    and e.get("reason") in ("authentication_required", "identity_not_authorized", "policy_disabled")]
    blocked = sum(e["forwarded"] is False for e in unauthorized)
    illegal = (sum(e["forwarded"] is True for e in unauthorized)
               if unauthorized and all(e["forwarded"] is not None for e in unauthorized) else None)
    latency = sorted(e["latency_ms"] for e in decisions if "latency_ms" in e)
    behavior = [e for e in events if e["source"] == "behavior" and e["result"] in ("success", "failed")]
    success = sum(e["result"] == "success" for e in behavior)
    hits = Counter(f"{e['policy_id']}:{e['policy_version']}" for e in decisions
                   if e["policy_id"] and e["policy_version"])
    out = dict(requests=direct + len(decisions), guard_requests=len(decisions), direct_tests=direct,
               guard_reports=guard_reports, guard_tests=via_guard, unauthorized=len(unauthorized), blocked=blocked,
               block_rate=blocked / len(unauthorized) if unauthorized else None,
               illegal_forwarded=illegal, behavior_total=len(behavior), behavior_success=success,
               behavior_rate=success / len(behavior) if behavior else None, policy_hits=dict(hits))
    for rank in (50, 95, 99):
        out[f"p{rank}_ms"] = latency[math.ceil(rank * len(latency) / 100) - 1] if latency else None
    return out


class Hub:
    """Trusted ingest from authenticated transport. Only /report accepts external test data."""

    def __init__(self, path):
        self.lock = threading.Lock()
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=3)
        with self.db:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS demo_events (
                    seq INTEGER PRIMARY KEY, run TEXT NOT NULL, source TEXT NOT NULL,
                    mode TEXT NOT NULL, path TEXT NOT NULL, kind TEXT NOT NULL,
                    request TEXT NOT NULL, eid TEXT NOT NULL, body TEXT NOT NULL,
                    UNIQUE(run,source,mode,eid), UNIQUE(run,source,mode,path,kind,request)
                );
                CREATE INDEX IF NOT EXISTS demo_timeline ON demo_events(run,seq);
                CREATE INDEX IF NOT EXISTS demo_latest ON demo_events(run,source,mode,seq);
            """)

    def close(self):
        with self.lock:
            self.db.close()

    def ingest(self, source, event):
        item = normalize(source, event)
        run, mode = item["demo_run_id"], item["data_mode"]
        # A guard request can yield both a receipt and an activation event. Caller request IDs
        # are not unique on the wire. The guard issues its own independent event IDs.
        dedup = item["event_id"] if source == "guard" else item["request_id"]
        key = (run, source, mode, item["access_path"], item["event_type"], dedup)
        with self.lock, self.db:
            cur = self.db.execute(
                "INSERT OR IGNORE INTO demo_events(run,source,mode,path,kind,request,eid,body) VALUES(?,?,?,?,?,?,?,?)",
                (*key, item["event_id"], json.dumps(item, ensure_ascii=False)))
            if cur.rowcount == 1:
                return dict(item, seq=cur.lastrowid)
            row = self.db.execute(
                "SELECT seq,body FROM demo_events WHERE run=? AND source=? AND mode=? AND path=? AND kind=? AND request=?",
                key).fetchone()
            check(row, "conflicting event ID")
            seq, saved = row
            previous = json.loads(saved)
            volatile = {"received_at"} if "timestamp" in event else {"received_at", "timestamp"}
            check(all(previous.get(k) == item.get(k) for k in item.keys() | previous.keys() if k not in volatile),
                  "conflicting event")
            return dict(previous, seq=seq)

    def revision(self):
        with self.lock:
            return self.db.execute("SELECT coalesce(max(seq),0) FROM demo_events").fetchone()[0]

    def snapshot(self, run_id=None, before=None):
        if run_id is not None:
            identifier(run_id, "run_id")
        with self.lock:
            runs = [r[0] for r in self.db.execute(
                "SELECT run FROM demo_events GROUP BY run ORDER BY max(seq) DESC")]
            run = run_id or (runs[0] if runs else None)
            events = [dict(json.loads(body), seq=seq) for seq, body in self.db.execute(
                "SELECT seq,body FROM demo_events WHERE run=? AND seq<? ORDER BY seq DESC LIMIT 100",
                (run, before if before is not None else 2**63 - 1))]
            latest = {}
            for source in SOURCES:
                row = self.db.execute(
                    "SELECT seq,body FROM demo_events WHERE run=? AND source=? AND mode='live' ORDER BY seq DESC LIMIT 1",
                    (run, source)).fetchone()
                latest[source] = dict(json.loads(row[1]), seq=row[0]) if row else None
            # Keep selected evidence visible when telemetry pushes it off the current page.
            activity = [dict(json.loads(body), seq=seq) for seq, body in self.db.execute(
                "SELECT seq,body FROM demo_events WHERE run=? AND source != 'jetson' ORDER BY seq DESC", (run,))]
            live = [e for e in activity if e["data_mode"] == "live"]
            by_path = [dict(source=s, access_path=p, data_mode=m, events=n, count=count)
                       for s, p, m, n, count in self.db.execute(
                           """SELECT source,path,mode,count(*),sum(coalesce(json_extract(body,'$.count'),1))
                              FROM demo_events WHERE run=? GROUP BY source,path,mode""", (run,))]
        # Keep the two observations independent of pagination, replay and telemetry.
        reports = {path: next((e for e in live if e["source"] == "reporter" and e["access_path"] == path), None)
                   for path in ("direct", "guard")}
        match = next((e for e in live if reports["guard"] and e["source"] == "guard"
                      and e["event_type"] == "decision" and e["action"] in ("precheck", "probe")
                      and e["request_id"] == reports["guard"]["request_id"]), None)
        return dict(demo_run_id=run, runs=runs, events=events, latest=latest,
                    live_reports=reports, report_decision=match,
                    last_test=next((e for e in activity if e["source"] == "reporter"), None),
                    last_decision=next((e for e in activity if e["event_type"] == "decision"), None),
                    last_root=next((e for e in activity if e.get("root_evidence_ref")), None),
                    last_action=next((e for e in activity if e["event_type"] in ("decision", "test", "behavior")), None),
                    metrics=metrics(live), by_path=by_path)


async def read_report(request):
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BODY:
            raise HTTPException(413, "report too large")
        body.extend(chunk)
    return json.loads(body.decode("utf8"), object_pairs_hook=unique_fields)


def register(app, hub, authorize):
    @app.post("/api/demo/report")
    async def report(request: Request):
        authorize(request, "reporter")
        try:
            event = await asyncio.wait_for(read_report(request), timeout=3)
            return await asyncio.to_thread(hub.ingest, "reporter", event)
        except asyncio.TimeoutError:
            raise HTTPException(408, "report timeout") from None
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise HTTPException(422, "invalid or conflicting report") from None

    @app.get("/api/demo/events")
    def events(request: Request, run_id: str | None = None, before: int | None = None):
        authorize(request, "viewer")
        try:
            return hub.snapshot(run_id, before)
        except (ValueError, OverflowError):
            raise HTTPException(422, "invalid history cursor") from None

    @app.get("/api/demo/stream")
    async def stream(request: Request, run_id: str | None = None):
        authorize(request, "viewer")
        if run_id is not None and not IDENTIFIER.fullmatch(run_id):
            raise HTTPException(422, "invalid run_id")

        async def push():
            revision = None
            idle = 0
            while True:
                current = await asyncio.to_thread(hub.revision)
                if current != revision:
                    snapshot = await asyncio.to_thread(hub.snapshot, run_id)
                    yield f"id: {current}\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
                    revision, idle = current, 0
                elif idle >= 30:
                    yield ": heartbeat\n\n"
                    idle = 0
                idle += 1
                await asyncio.sleep(.5)

        return StreamingResponse(push(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
