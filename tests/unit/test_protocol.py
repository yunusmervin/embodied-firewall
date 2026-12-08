import json
import unittest

from protocols.efw import MAX_FRAME, Frame, ProtocolError, decode, encode


class ProtocolTests(unittest.TestCase):
    def setUp(self):
        self.command = Frame("command", "go2", {"action": "move", "x": .2, "y": 0, "yaw": 0, "duration_ms": 200}, "f" * 32)

    def test_command_round_trip(self):
        self.assertEqual(decode(encode(self.command)), self.command)
        crouch = Frame("command", "go2", {"action": "crouch"}, "e" * 32)
        self.assertEqual(decode(encode(crouch)), crouch)
        with self.assertRaises(ProtocolError):
            encode(Frame("command", "go2", {"action": "crouch", "speed": 1}, "e" * 32))

    def test_reject_invalid_version_or_json_shape(self):
        original = json.loads(encode(self.command))
        for version in (True, 0, 2):
            original["v"] = version
            with self.assertRaises(ProtocolError):
                decode(json.dumps(original).encode() + b"\n")
        for bad in (b'[]\n', b'{"v":1,"v":1}\n', b"\xff\n", b"{}"):
            with self.assertRaises(ProtocolError):
                decode(bad)

    def test_reject_length_and_out_of_range(self):
        with self.assertRaises(ProtocolError):
            decode(b"x" * MAX_FRAME + b"\n")
        for x in (True, float("nan"), float("inf"), .51, None):
            frame = Frame("command", "go2", dict(self.command.payload, x=x), "f" * 32)
            with self.assertRaises(ProtocolError):
                encode(frame)

    def test_reject_ids_and_invalid_payloads(self):
        for frame in (
            Frame("hello", "go2", {"role": ["robot"]}),
            Frame("heartbeat", "go2", {}, "0" * 32),
            Frame("command", "bad id", {"action": "stop"}, "0" * 32),
            Frame("command", "go2", {"action": "move"}, "0" * 32),
            Frame("state", "go2", {"sim_ready": True}),
        ):
            with self.assertRaises(ProtocolError):
                encode(frame)
