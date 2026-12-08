import tempfile
import unittest
from pathlib import Path

import httpx

from cloud.backend.hil import Center, create_app
from cloud.backend.management import Management
from gateway.crypto.pki import create_ca, issue
from protocols.efw import Frame


class LocalCenter(Center):
    def __init__(self):
        super().__init__("127.0.0.1")
        self.gateway_state = {"enabled": True, "fingerprint": "a" * 64, "policy_version": 1}

    async def manage(self, payload):
        if payload["action"] == "device":
            self.gateway_state.update({key: payload[key] for key in ("enabled", "fingerprint")})
        elif payload["action"] == "policy":
            self.gateway_state["policy_version"] = payload["policy"]["version"]
        self.management_view = dict(self.gateway_state)
        return Frame("management_result", self.robot_id, {"ok": True, "management": self.management_view}, "f" * 32)


class ManagementTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.ca = self.root / "ca"
        create_ca(self.ca)
        issue(self.ca, self.root / "robot", "robot", "go2-sim")
        self.store = Management(self.root / "control.db", self.ca / "ca.pem")
        self.store.bootstrap("go2-sim", self.root / "robot/cert.pem")
        self.center = LocalCenter()
        app = create_app(self.center, "127.0.0.1", 0, b"o" * 40, management=self.store, admin_token=b"a" * 40)
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://loopback")
        self.addAsyncCleanup(self.client.aclose)
        self.operator = {"Authorization": "Bearer " + "o" * 40}
        self.admin = {"Authorization": "Bearer " + "a" * 40}

    async def test_registration_and_role_permissions(self):
        self.assertEqual((await self.client.get("/api/dashboard")).status_code, 401)
        record = {"id": "other-sim", "label": "Offline simulator"}
        self.assertEqual((await self.client.post("/api/devices", headers=self.operator, json=record)).status_code, 403)
        self.assertEqual((await self.client.post("/api/devices", headers=self.admin, json=record)).status_code, 201)
        self.assertEqual((await self.client.post("/api/devices", headers=self.admin, json=record)).status_code, 409)
        result = (await self.client.get("/api/dashboard", headers=self.operator)).json()
        self.assertFalse(result["admin"])
        self.assertFalse(next(d for d in result["devices"] if d["id"] == "other-sim")["online"])
        self.assertIn("device_registered", {event["event"] for event in result["events"]})

    async def test_bootstrap_policy_is_visible_as_confirmed_baseline(self):
        baseline = Path("configs/policy.example.json")
        self.store.bootstrap_policy(baseline)
        self.store.bootstrap_policy(baseline)
        self.center.management_view = dict(self.center.gateway_state)
        dashboard = (await self.client.get("/api/dashboard", headers=self.operator)).json()
        policy = dashboard["policy_history"][0]
        self.assertEqual(policy["version"], dashboard["gateway"]["confirmed"]["policy_version"])
        self.assertTrue(policy["acknowledged"])
        self.assertEqual(policy["rules"][0]["max_speed"], .3)

    async def test_certificate_validation_rotation_and_revoke(self):
        path = "/api/devices/go2-sim/certificates"
        untrusted = self.root / "untrusted"
        create_ca(untrusted)
        issue(untrusted, self.root / "wrong", "robot", "go2-sim")
        self.assertEqual((await self.client.post(path, headers=self.admin, json={
            "pem": (self.root / "wrong/cert.pem").read_text(),
        })).status_code, 422)
        issue(self.ca, self.root / "new", "robot", "go2-sim")
        certificate = {"pem": (self.root / "new/cert.pem").read_text()}
        self.assertEqual((await self.client.post(path, headers=self.operator, json=certificate)).status_code, 403)
        staged = (await self.client.post(path, headers=self.admin, json=certificate)).json()
        url = f"{path}/{staged['fingerprint']}"
        self.assertEqual((await self.client.post(url + "/activate", headers=self.admin)).status_code, 200)
        self.assertEqual(self.center.gateway_state["fingerprint"], staged["fingerprint"])
        self.assertEqual((await self.client.post(url + "/revoke", headers=self.admin)).status_code, 200)
        self.assertFalse(self.center.gateway_state["enabled"])
        persisted = self.store.find_certificate("go2-sim", "revoked", staged["fingerprint"])
        self.assertFalse(persisted["expired"])
        enabled = "/api/devices/go2-sim/enabled"
        rejected = await self.client.post(enabled, headers=self.admin, json={"enabled": True})
        self.assertEqual(rejected.status_code, 409)
        self.assertFalse(self.store.enabled("go2-sim"))
        issue(self.ca, self.root / "replacement", "robot", "go2-sim")
        replacement = await self.client.post(path, headers=self.admin, json={
            "pem": (self.root / "replacement/cert.pem").read_text(),
        })
        fingerprint = replacement.json()["fingerprint"]
        self.assertEqual((await self.client.post(f"{path}/{fingerprint}/activate", headers=self.admin)).status_code, 200)
        self.assertFalse(self.center.gateway_state["enabled"])
        self.assertEqual((await self.client.post(enabled, headers=self.admin, json={"enabled": True})).status_code, 200)
        self.assertTrue(self.center.gateway_state["enabled"])
        self.assertEqual(self.center.gateway_state["fingerprint"], fingerprint)

    async def test_policy_version_and_acknowledged_rollback(self):
        rule = {"role": "cloud", "subject": "cloud", "target": "go2-sim", "commands": ["status"],
                "max_speed": .2, "max_yaw": .4, "max_duration_ms": 1000}
        drafted = (await self.client.post("/api/policies", headers=self.admin, json={"rules": [rule]})).json()
        version = drafted["version"]
        self.assertEqual(version, 2)
        premature = await self.client.post(f"/api/policies/{version}/rollback", headers=self.admin)
        self.assertEqual(premature.status_code, 404)
        ack = await self.client.post(f"/api/policies/{version}/apply", headers=self.admin)
        self.assertEqual(ack.json()["version"], version)
        rolled = await self.client.post(f"/api/policies/{version}/rollback", headers=self.admin)
        self.assertEqual(rolled.json()["version"], version + 1)
        self.assertEqual(self.store.policy(version + 1, applied=True)["rules"], [rule])
