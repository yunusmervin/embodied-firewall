import asyncio
import json
import ssl
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

from cloud.backend.hil import Center, create_app
from gateway.crypto.pki import create_ca, issue
from gateway.crypto.transport import Transport, identify
from gateway.identity.registry import Registry
from gateway.policy.rules import Policies
from gateway.transport.service import Gateway, GatewayConfig
from protocols.efw import Frame, Link, ProtocolError


class SecureTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.ca = self.root / "ca"
        create_ca(self.ca)

    def device(self, name, role, device_id, **dates):
        path = self.root / name
        fingerprint = issue(self.ca, path, role, device_id, **dates)
        db = Registry(path / "identities.db")
        db.initialize()
        return path, fingerprint

    async def exercise_pair(self, client_role, client_id, server_role, server_id, case):
        client, client_fp = self.device("client", client_role, client_id)
        server, server_fp = self.device("server", server_role, server_id)
        registry = Registry(server / "identities.db")
        registry.bind(client_role, client_id, client_fp)
        Registry(client / "identities.db").bind(server_role, server_id, server_fp)
        source = Transport(client, client=True)
        destination = Transport(server, server=True)
        verdict = asyncio.Queue()

        async def accept(reader, writer):
            link = Link(reader, writer)
            try:
                binding = await identify(destination, link, server_role, server_id, client_role, client_id, initiator=False)
                verdict.put_nowait("accepted")
                await destination.watch(client_role, client_id, binding)
            except (ProtocolError, OSError, asyncio.TimeoutError):
                verdict.put_nowait("closed")
            finally:
                await link.close()

        listener = await asyncio.start_server(accept, "127.0.0.1", 0, **destination.incoming())
        async with listener:
            port = listener.sockets[0].getsockname()[1]

            async def connect(transport=source, identity=server_id):
                return Link(*await asyncio.open_connection("127.0.0.1", port, **transport.outgoing(server_role, identity)))

            link = await connect()
            try:
                await identify(source, link, client_role, client_id, server_role, server_id, initiator=True)
                self.assertEqual(link.writer.get_extra_info("ssl_object").version(), "TLSv1.3")
                self.assertEqual(await asyncio.wait_for(verdict.get(), 3), "accepted")
                if case == "lifecycle":
                    registry.enable(client_role, client_id, False)
                    self.assertEqual(await asyncio.wait_for(verdict.get(), 3), "closed")
                    self.assertEqual(await asyncio.wait_for(link.reader.read(), 3), b"")
                    rejected = await connect()
                    try:
                        with self.assertRaises(ConnectionError):
                            await identify(source, rejected, client_role, client_id, server_role, server_id, initiator=True)
                        self.assertEqual(await asyncio.wait_for(verdict.get(), 3), "closed")
                    finally:
                        await rejected.close()
                    updated, updated_fp = self.device("updated", client_role, client_id)
                    Registry(updated / "identities.db").bind(server_role, server_id, server_fp)
                    registry.bind(client_role, client_id, updated_fp)
                    registry.enable(client_role, client_id, True)
                    obsolete = await connect()
                    try:
                        self.assertEqual(await asyncio.wait_for(obsolete.reader.read(), 3), b"")
                        self.assertEqual(await asyncio.wait_for(verdict.get(), 3), "closed")
                    finally:
                        await obsolete.close()
                    updated_source = Transport(updated, client=True)
                    rotated = await connect(updated_source)
                    try:
                        await identify(updated_source, rotated, client_role, client_id, server_role, server_id, initiator=True)
                        self.assertEqual(await asyncio.wait_for(verdict.get(), 3), "accepted")
                    finally:
                        await rotated.close()
                    registry.enable(client_role, client_id, False)
                    self.assertEqual(await asyncio.wait_for(verdict.get(), 3), "closed")
                else:
                    registry.enable(client_role, client_id, False)
                    self.assertEqual(await asyncio.wait_for(verdict.get(), 3), "closed")
                    bad, _ = self.device("bad", client_role, "wrong-device")
                    Registry(bad / "identities.db").bind(server_role, server_id, server_fp)
                    bad_source = Transport(bad, client=True)
                    wrong = await connect(bad_source)
                    try:
                        with self.assertRaises(ConnectionError):
                            await identify(bad_source, wrong, client_role, client_id, server_role, server_id, initiator=True)
                        self.assertEqual(await asyncio.wait_for(verdict.get(), 3), "closed")
                    finally:
                        await wrong.close()
                    with self.assertRaises(ssl.SSLCertVerificationError):
                        await connect(identity="wrong-server")
                    clear = Link(*await asyncio.open_connection("127.0.0.1", port))
                    try:
                        await clear.write(Frame("hello", client_id, {"role": client_role}))
                        self.assertEqual(await asyncio.wait_for(clear.reader.read(), 3), b"")
                    finally:
                        await clear.close()
                    expired, _ = self.device("expired", client_role, client_id,
                                             before=datetime.now(timezone.utc) - timedelta(days=3),
                                             after=datetime.now(timezone.utc) - timedelta(days=2))
                    unaccepted = await connect(Transport(expired, client=True))
                    try:
                        self.assertEqual(await asyncio.wait_for(unaccepted.reader.read(), 3), b"")
                    finally:
                        await unaccepted.close()
                    unknown_ca = self.root / "other-ca"
                    create_ca(unknown_ca)
                    foreign = self.root / "foreign"
                    issue(unknown_ca, foreign, client_role, client_id)
                    Registry(foreign / "identities.db").initialize()
                    # Use the same trusted server roots while presenting a foreign client chain.
                    (foreign / "ca.pem").write_bytes((client / "ca.pem").read_bytes())
                    unaccepted = await connect(Transport(foreign, client=True))
                    try:
                        self.assertEqual(await asyncio.wait_for(unaccepted.reader.read(), 3), b"")
                    finally:
                        await unaccepted.close()
            finally:
                await link.close()

    async def test_robot_gateway_tls(self):
        await self.exercise_pair("robot", "go2-sim", "gateway", "rk3588", "reject")

    async def test_gateway_cloud_tls(self):
        await self.exercise_pair("gateway", "rk3588", "cloud", "cloud", "reject")

    async def test_disabled_certificate_closes_session_and_rotation(self):
        await self.exercise_pair("robot", "go2-sim", "gateway", "rk3588", "lifecycle")

    async def test_operator_requires_token(self):
        center = Center("127.0.0.1")
        token = b"x" * 40
        app = create_app(center, "127.0.0.1", 0, token)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://loopback") as client:
            self.assertEqual((await client.get("/devices/go2-sim")).status_code, 401)
            result = await client.get("/devices/go2-sim", headers={"Authorization": "Bearer " + token.decode()})
            self.assertEqual(result.status_code, 200)

    def test_policy_limits_expiry_duplicate_updates_and_audit(self):
        server, _ = self.device("server", "gateway", "rk3588")
        path = self.root / "policy.json"
        baseline = json.loads(Path("configs/policy.example.json").read_text())
        path.write_text(json.dumps(baseline))
        transport = Transport(server, server=True)
        gateway = Gateway(GatewayConfig("127.0.0.1", "go2-sim"), transport, Policies(path, transport.registry))
        now = time.time_ns() // 1_000_000
        good = Frame("command", "go2-sim", {"action": "stand"}, "1" * 32, now + 3000)
        with self.assertLogs("efw.audit", level="INFO") as audit:
            self.assertIsNone(gateway.validate_request(good))
        self.assertIn("policy_decision", audit.output[0])
        self.assertIn(good.request_id, audit.output[0])
        crouch = Frame("command", "go2-sim", {"action": "crouch"}, "5" * 32, now + 3000)
        self.assertIsNone(gateway.validate_request(crouch))
        reconstructed = Gateway(GatewayConfig("127.0.0.1", "go2-sim"), transport, Policies(path, transport.registry))
        self.assertEqual(reconstructed.validate_request(good), "duplicate")
        expired = Frame("command", "go2-sim", {"action": "stand"}, "2" * 32, now - 1)
        self.assertEqual(gateway.validate_request(expired), "expired")
        fast = Frame("command", "go2-sim", {"action": "move", "x": .4, "y": 0, "yaw": 0, "duration_ms": 100},
                     "3" * 32, now + 3000)
        self.assertEqual(gateway.validate_request(fast), "denied")
        denied = Frame("command", "go2-sim", {"action": "stand"}, "4" * 32, now + 3000)
        path.write_text(json.dumps({"version": 2, "rules": []}))
        self.assertEqual(gateway.validate_request(denied), "denied")
        path.write_text(json.dumps(baseline))
        self.assertEqual(gateway.validate_request(denied), "denied")
        restarted = Gateway(GatewayConfig("127.0.0.1", "go2-sim"), transport, Policies(path, transport.registry))
        self.assertEqual(restarted.validate_request(denied), "denied")
