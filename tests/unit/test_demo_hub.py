"""Local-only fixtures. No tests interact with the robot or real attack reports."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from unittest.mock import patch
import socket
import uvicorn
import tempfile
import unittest

from fastapi import FastAPI, HTTPException
import httpx

from cloud.backend.demo_hub import Hub, MAX_BODY, register
from deployment.test_reporter import send

REPORT = dict(demo_run_id="unit", request_id="report", timestamp="2026-01-01T00:00:00Z",
              access_path="direct", result="reachable", count=2, data_mode="live")
DECISION = dict(demo_run_id="unit", event_type="decision", request_id="decision", action="precheck",
                policy_id="ota", policy_version=3, result="denied", forwarded=False,
                reason="identity_not_authorized", latency_ms=2.5)


class HubTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "events.db"
        self.hub = Hub(self.path)
        self.addCleanup(self.hub.close)

    def test_independent_metrics_and_dedup(self):
        with ThreadPoolExecutor(max_workers=4) as pool:
            events = list(pool.map(lambda _: self.hub.ingest("guard", DECISION), range(12)))
        self.assertEqual(len({event["seq"] for event in events}), 1)
        self.hub.ingest("reporter", REPORT)
        self.hub.ingest("reporter", dict(REPORT, access_path="guard", request_id="decision", count=1))
        for mode in ("history", "replay"):
            self.hub.ingest("reporter", dict(REPORT, count=43, data_mode=mode, evidence_ref="fixture"))
        self.hub.ingest("jetson", dict(demo_run_id="unit", details={"ota_listening": True, "password": "removed"}))
        for result in ("success", "failed", "denied"):
            self.hub.ingest("behavior", dict(demo_run_id="unit", result=result))
        self.hub.ingest("guard", dict(DECISION, request_id="allowed", result="allowed", latency_ms=5))
        self.hub.ingest("guard", dict(DECISION, request_id="invalid", reason="invalid_request"))
        self.hub.ingest("guard", dict(DECISION, request_id="missing", policy_version=0, reason="no_policy"))
        snapshot = self.hub.snapshot()
        self.assertEqual(snapshot["latest"]["jetson"]["details"], {"ota_listening": True})
        self.assertEqual(snapshot["latest"]["jetson"]["evidence_trust_level"], "auxiliary_untrusted")
        values = snapshot["metrics"]
        self.assertEqual(values["requests"], 5)
        self.assertEqual(values["policy_hits"], {"ota:3": 2})
        self.assertEqual(values["blocked"], 1)
        self.assertEqual(values["unauthorized"], 1)
        self.assertEqual(values["illegal_forwarded"], 0)
        self.assertEqual(values["block_rate"], 1)
        self.assertEqual(values["behavior_rate"], .5)
        self.assertEqual(values["p50_ms"], 2.5)
        self.assertEqual(values["p99_ms"], 5)
        self.assertEqual(values["direct_tests"], 2)
        self.assertEqual(values["guard_tests"], 3)
        self.assertIsNone(self.hub.snapshot("other")["metrics"]["block_rate"])
        self.assertIsNone(self.hub.snapshot("other")["metrics"]["illegal_forwarded"])
        reader = Hub(self.path)
        self.addCleanup(reader.close)
        self.assertEqual(reader.snapshot(), snapshot)
        self.assertEqual(len(reader.snapshot("unit", before=2)["events"]), 1)

    def test_policy_transitions_and_unknown_forwarding(self):
        for result in ("received", "active"):
            self.hub.ingest("guard", dict(DECISION, event_type="policy", event_id=result, result=result))
        self.assertEqual(len(self.hub.snapshot()["events"]), 2)
        self.hub.ingest("guard", dict(DECISION, forwarded=None))
        m = self.hub.snapshot()["metrics"]
        self.assertEqual(m["blocked"], 0)
        self.assertIsNone(m["illegal_forwarded"])
        self.hub.ingest("guard", dict(DECISION, demo_run_id="other", forwarded=True))
        self.assertEqual(self.hub.snapshot("other")["metrics"]["illegal_forwarded"], 1)
        self.hub.ingest("jetson", dict(details={"wifi": "up"}))
        self.assertEqual(self.hub.snapshot()["demo_run_id"], "unassigned")

    def test_integrity(self):
        self.hub.ingest("reporter", REPORT)
        for changed in (dict(count=True), dict(count=-2), dict(count=3), dict(data_mode="history"),
                        dict(source="guard"), dict(raw="sensitive"), dict(root_evidence_ref="fixture"),
                        dict(result="root_confirmed"), dict(timestamp="2026-01-01"), dict(access_path="unknown")):
            with self.assertRaises(ValueError):
                self.hub.ingest("reporter", dict(REPORT, **changed))
        with self.assertRaises(ValueError):
            self.hub.ingest("guard", dict(DECISION, forwarded=0))
        with self.assertRaises(ValueError):
            self.hub.ingest("guard", dict(DECISION, latency_ms=float("nan")))
        self.assertEqual(len(self.hub.snapshot()["events"]), 1)

    def test_cli_refuses_mode_relabel(self):
        token = self.path.with_suffix(".token")
        token.touch(mode=0o600)
        token.write_text("fixture")
        path = self.path.with_suffix(".jsonl")
        path.write_text(json.dumps(REPORT))
        with self.assertRaisesRegex(ValueError, "mode mismatch"):
            send(1, token, path)


class ApiTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        def auth(request, role):
            if request.headers.get("Authorization") != "Bearer " + role:
                raise HTTPException(403)
        self.hub = Hub(":memory:")
        self.addCleanup(self.hub.close)
        self.app = FastAPI()
        register(self.app, self.hub, auth)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app), base_url="http://local")
        self.addAsyncCleanup(self.client.aclose)

    async def test_roles_limits_and_history(self):
        url = "/api/demo/report"
        self.assertEqual((await self.client.post(url, json=REPORT)).status_code, 403)
        self.assertEqual((await self.client.get("/api/demo/stream")).status_code, 403)
        self.client.headers["Authorization"] = "Bearer reporter"
        self.assertEqual((await self.client.get("/api/demo/events")).status_code, 403)
        self.assertEqual((await self.client.post(url, content=b"x" * (MAX_BODY + 1))).status_code, 413)
        self.assertEqual((await self.client.post(url, content=b'{"a":0,"a":1}')).status_code, 422)
        self.assertEqual((await self.client.post(url, json=dict(REPORT, source="jetson"))).status_code, 422)
        self.assertEqual((await self.client.post(url, json=REPORT)).status_code, 200)
        self.client.headers["Authorization"] = "Bearer viewer"
        self.assertEqual((await self.client.post(url, json=REPORT)).status_code, 403)
        self.assertEqual((await self.client.get("/api/demo/events?run_id=unit")).json()["events"][0]["source"], "reporter")
        self.assertEqual((await self.client.get("/api/demo/events?run_id=...")).status_code, 422)

    async def test_cli_live_loopback_and_history(self):
        with tempfile.TemporaryDirectory() as directory, socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
            token_file = Path(directory) / "credential"
            token_file.touch(mode=0o600)
            token_file.write_text("reporter")
            path = Path(directory) / "input.jsonl"
            record = {**REPORT, "data_mode": "history", "evidence_ref": "unit-fixture"}
            path.write_text(json.dumps(record) + "\n" + json.dumps(record) + "\n")
            server = uvicorn.Server(uvicorn.Config(self.app, log_level="error", ws="none", lifespan="off"))
            run = asyncio.create_task(server.serve(sockets=[sock]))
            try:
                async with asyncio.timeout(3):
                    while not server.started:
                        await asyncio.sleep(.01)
                await asyncio.to_thread(send, port, token_file, path)
                state = self.hub.snapshot()
                self.assertEqual(state["metrics"]["requests"], 0)
                self.assertEqual(state["last_test"]["evidence_ref"], "unit-fixture")
                self.assertEqual(len(state["events"]), 1)
            finally:
                server.should_exit = True
                await asyncio.wait_for(run, 3)

    async def test_report_timeout(self):
        self.client.headers["Authorization"] = "Bearer reporter"
        with patch("cloud.backend.demo_hub.read_report", side_effect=asyncio.TimeoutError):
            response = await self.client.post("/api/demo/report", json=REPORT)
        self.assertEqual(response.status_code, 408)
        self.assertEqual(self.hub.revision(), 0)

    async def test_stream_changes(self):
        from fastapi import Request
        stream = next(r.endpoint for r in self.app.routes if getattr(r, "path", "") == "/api/demo/stream")
        request = Request({"type": "http", "headers": [(b"authorization", b"Bearer viewer")]})
        response = await stream(request)
        self.assertIn("id: 0", await anext(response.body_iterator))
        self.hub.ingest("reporter", REPORT)
        self.assertIn("id: 1", await asyncio.wait_for(anext(response.body_iterator), 2))
        await response.body_iterator.aclose()
