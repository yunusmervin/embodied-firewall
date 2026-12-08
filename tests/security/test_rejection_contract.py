"""Explicit rejection contract for authorized local security experiments."""

import json
import time

from tests.security import test_core as core
from protocols.efw import Frame, ProtocolError, decode, encode
from gateway.crypto.transport import Transport
from gateway.policy.rules import Policies
from gateway.transport.service import Gateway, GatewayConfig


class RejectionContractTests(core.SecureTests):
    """Inherited TLS tests cover wrong CA, identity, expiry, and plaintext."""

    def test_tampered_and_duplicate_wire_fields_are_rejected(self):
        frame = Frame("command", "go2-sim", {"action": "stand"}, "a" * 32)
        baseline = json.loads(encode(frame))
        cases = (
            {**baseline, "v": 2},
            {**baseline, "payload": {"action": "move", "x": .9}},
            {**baseline, "request_id": "invalid"},
        )
        for tampered in cases:
            with self.subTest(payload=tampered):
                with self.assertRaises(ProtocolError):
                    decode(json.dumps(tampered).encode() + b"\n")
        with self.assertRaises(ProtocolError):
            decode(encode(frame).replace(b'"v":1', b'"v":1,"v":1'))

    def test_replay_expiry_and_policy_denial_have_distinct_results(self):
        server, _ = self.device("gateway-local", "gateway", "rk3588")
        policy_path = self.root / "policy-local.json"
        policy_path.write_text(core.Path("configs/policy.example.json").read_text())
        transport = Transport(server, server=True)
        gateway = Gateway(GatewayConfig("127.0.0.1", "go2-sim"), transport, Policies(policy_path, transport.registry))
        now = time.time_ns() // 1_000_000
        good = Frame("command", "go2-sim", {"action": "status"}, "b" * 32, now + 3000)
        self.assertIsNone(gateway.validate_request(good))
        self.assertEqual(gateway.validate_request(good), "duplicate")
        old = Frame("command", "go2-sim", {"action": "status"}, "c" * 32, now - 1)
        self.assertEqual(gateway.validate_request(old), "expired")
        unauthorized = Frame("command", "other-sim", {"action": "status"}, "d" * 32, now + 3000)
        self.assertEqual(gateway.validate_request(unauthorized), "denied")
        over_speed = Frame("command", "go2-sim",
                           {"action": "move", "x": .4, "y": 0, "yaw": 0, "duration_ms": 900},
                           "e" * 32, now + 3000)
        self.assertEqual(gateway.validate_request(over_speed), "denied")
