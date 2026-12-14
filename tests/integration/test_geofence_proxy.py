import http.server
import json
import os
import tempfile
import threading
import unittest
from pathlib import Path

import httpx

from cloud.backend.geofence_proxy import settings
from cloud.backend.hil import create_app
from cloud.backend.management import Management
from gateway.crypto.pki import create_ca, issue
from cloud.backend.hil import Center


class LocalCenter(Center):
    def __init__(self):
        super().__init__("127.0.0.1")


class Stub(http.server.BaseHTTPRequestHandler):
    seen = []

    def do_GET(self):
        Stub.seen.append(("GET", self.path, None))
        self._reply({"ok": True, "fences": []})

    def do_POST(self):
        data = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        Stub.seen.append(("POST", self.path, json.loads(data)))
        self._reply({"ok": True})

    def _reply(self, value):
        body = json.dumps(value).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class GeofenceProxyTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        stub = f"http://127.0.0.1:{server.server_port}"
        env = {f"EFW_GEOFENCE_{name}": stub for name in
               ("REAL_ASTAR", "REAL_GUARD", "SIM_ASTAR", "SIM_CONTROL", "SIM_STREAM")}
        saved = dict(os.environ)
        os.environ.update(env)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(saved)))
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        create_ca(root / "ca")
        issue(root / "ca", root / "robot", "robot", "go2-sim")
        store = Management(root / "control.db", root / "ca/ca.pem")
        app = create_app(LocalCenter(), "127.0.0.1", 0, b"o" * 40, management=store, admin_token=b"a" * 40)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://loopback")
        self.addAsyncCleanup(self.client.aclose)
        self.operator = {"Authorization": "Bearer " + "o" * 40}
        self.admin = {"Authorization": "Bearer " + "a" * 40}
        Stub.seen.clear()

    async def test_requires_login(self):
        self.assertEqual((await self.client.get("/api/geofence/config")).status_code, 401)
        self.assertEqual((await self.client.get("/api/geofence/sim/astar/geofence")).status_code, 401)

    async def test_operator_reads_but_cannot_write(self):
        read = await self.client.get("/api/geofence/sim/astar/geofence", headers=self.operator)
        self.assertEqual(read.json()["ok"], True)
        for path in ("/api/geofence/sim/astar/geofence", "/api/geofence/real/guard/config",
                     "/api/geofence/sim/control/teleop"):
            denied = await self.client.post(path, headers=self.operator, json={})
            self.assertIn(denied.status_code, (401, 403), path)
        self.assertEqual([item for item in Stub.seen if item[0] == "POST"], [])

    async def test_admin_write_is_forwarded(self):
        result = await self.client.post("/api/geofence/real/astar/geofence", headers=self.admin,
                                        json={"points": [[0, 0]], "mode": "forbid", "name": "x"})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(Stub.seen[-1], ("POST", "/geofence", {"points": [[0, 0]], "mode": "forbid", "name": "x"}))

    async def test_only_listed_paths_are_forwarded(self):
        for method, path in (("GET", "/api/geofence/sim/astar/admin"), ("POST", "/api/geofence/real/astar/plan"),
                             ("POST", "/api/geofence/sim/control/shell"), ("GET", "/api/geofence/other/astar/health")):
            result = await self.client.request(method, path, headers=self.admin, json={} if method == "POST" else None)
            self.assertEqual(result.status_code, 404, path)
        self.assertEqual(Stub.seen, [])
        plan = await self.client.post("/api/geofence/sim/astar/plan", headers=self.admin, json={})
        self.assertEqual(plan.status_code, 200)

    async def test_unreachable_service_reports_chinese_error(self):
        os.environ.pop("EFW_GEOFENCE_SIM_ASTAR")
        from cloud.backend.geofence_proxy import forward
        reply = forward("http://127.0.0.1:9", "health")
        self.assertEqual(reply.status_code, 502)
        self.assertIn("连不上", json.loads(reply.body)["error"])
        self.assertEqual(settings({})["sim_astar"], "http://127.0.0.1:8765")


if __name__ == "__main__":
    unittest.main()
