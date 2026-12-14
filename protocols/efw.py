"""Bounded JSON-lines wire protocol shared by the three HIL nodes."""

import asyncio
import json
import math
import re
from dataclasses import dataclass

from protocols.go2_onboard import FORBIDDEN_ACTIONS, MOTION_ACTIONS, MOTION_CHECKS, MOTION_FAILURES, valid_motion_receipt

VERSION = 1
MAX_FRAME = 8192
HEARTBEAT_INTERVAL = 1.0
READ_TIMEOUT = 4.0
COMMAND_TIMEOUT = 4.0
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
REQUEST_ID = re.compile(r"[a-f0-9]{32}")
ERRORS = frozenset(("offline", "busy", "timeout", "unavailable", "disconnected", "denied", "expired", "duplicate", "conflict", "invalid")) | MOTION_FAILURES
ROLES = frozenset(("robot", "gateway", "cloud"))
KINDS = frozenset(("hello", "heartbeat", "presence", "command", "result", "state", "management", "management_result"))


class ProtocolError(ValueError):
    pass


def valid_id(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def number(value, maximum):
    return type(value) in (int, float) and -maximum <= value <= maximum


def fields(value, names):
    return isinstance(value, dict) and value.keys() == set(names)


def valid_state(state):
    real_fields = {"position_m", "velocity_mps", "yaw_rate_radps", "source"}
    real = isinstance(state, dict) and set(state) in (real_fields, real_fields | {"motion"})
    real = real and state["source"] == "go2-odometry"
    if not real and not fields(state, ("position_m", "velocity_mps", "yaw_rate_radps", "joint_positions_rad")):
        return False
    for key in ("position_m", "velocity_mps"):
        if not fields(state[key], ("x", "y")) or not all(number(v, 100_000) for v in state[key].values()):
            return False
    if real:
        motion = state.get("motion")
        return number(state["yaw_rate_radps"], 100_000) and (
            "motion" not in state or (
                fields(motion, ("standing", "stationary", "stop_latched", "ready_for_walk",
                                "marker", "body_height_m"))
                and all(type(motion[key]) is bool for key in ("standing", "stationary", "stop_latched", "ready_for_walk"))
                and type(motion["marker"]) is int and 0 <= motion["marker"] <= 0xFFFFFFFF
                and number(motion["body_height_m"], 10)
            )
        )
    joints = state["joint_positions_rad"]
    return (
        number(state["yaw_rate_radps"], 100_000)
        and isinstance(joints, dict) and 1 <= len(joints) <= 64
        and all(valid_id(name) and number(value, 100_000) for name, value in joints.items())
    )


def valid_command(payload):
    if not isinstance(payload, dict):
        return False
    action = payload.get("action")
    if action in ("stand", "crouch", "stop", "status", "resume_motion", *MOTION_CHECKS, *MOTION_ACTIONS, *FORBIDDEN_ACTIONS):
        return fields(payload, ("action",))
    if action != "move" or not fields(payload, ("action", "x", "y", "yaw", "duration_ms")):
        return False
    x, y, yaw, duration = (payload[key] for key in ("x", "y", "yaw", "duration_ms"))
    return (
        number(x, 0.5) and number(y, 0.5) and math.hypot(x, y) <= 0.5
        and number(yaw, 1.0) and type(duration) is int and 50 <= duration <= 2000
    )


def valid_fingerprint(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def valid_management(payload):
    if not isinstance(payload, dict):
        return False
    action = payload.get("action")
    if action == "describe":
        return fields(payload, ("action",))
    if action == "device":
        return fields(payload, ("action", "enabled", "fingerprint")) and (
            type(payload["enabled"]) is bool and valid_fingerprint(payload["fingerprint"])
        )
    return action == "policy" and fields(payload, ("action", "policy")) and isinstance(payload["policy"], dict)


def valid_management_state(payload):
    return fields(payload, ("enabled", "fingerprint", "policy_version")) and (
        type(payload["enabled"]) is bool and (payload["fingerprint"] is None or valid_fingerprint(payload["fingerprint"]))
        and type(payload["policy_version"]) is int and 0 <= payload["policy_version"] < 2**53
    )


def valid_payload(kind, payload):
    if kind == "hello":
        return fields(payload, ("role",)) and payload["role"] in tuple(ROLES)
    if kind == "heartbeat":
        return fields(payload, ())
    if kind == "presence":
        if fields(payload, ("online", "onboard_status")):
            status = payload["onboard_status"]
            return type(payload["online"]) is bool and status in (
                "online", "jetson_unreachable", "sdk_unavailable", "controller_unavailable",
            ) and payload["online"] == (status == "online")
        return (fields(payload, ("online",)) or fields(payload, ("online", "tls"))) and (
            type(payload["online"]) is bool and payload.get("tls") in (None, "TLSv1.3")
            and (payload["online"] or payload.get("tls") is None)
        )
    if kind == "command":
        return valid_command(payload)
    if kind == "state":
        return valid_state(payload)
    if kind == "management":
        return valid_management(payload)
    if kind == "management_result" and fields(payload, ("ok", "management")):
        return payload["ok"] is True and valid_management_state(payload["management"])
    if kind == "result" and isinstance(payload, dict) and payload.get("ok") is True:
        receipt = {name: value for name, value in payload.items() if name != "ok"}
        if valid_motion_receipt(receipt):
            return True
    if kind == "result" and fields(payload, ("ok", "stop_requested", "stop_acknowledged")):
        return all(value is True for value in payload.values())
    if kind == "result" and fields(payload, ("ok", "resumed")):
        return payload["ok"] is True and payload["resumed"] is True
    if kind == "result" and fields(payload, ("ok", "verified")):
        return payload["ok"] is True and payload["verified"] is True
    if kind == "result" and fields(payload, ("ok", "accepted")):
        return payload["ok"] is True and payload["accepted"] is True
    if kind == "result" and fields(payload, ("ok", "state")):
        return payload["ok"] is True and valid_state(payload["state"])
    return (fields(payload, ("ok", "error")) and payload["ok"] is False
            and payload["error"] in tuple(ERRORS))


@dataclass(frozen=True)
class Frame:
    kind: str
    device_id: str
    payload: dict
    request_id: str | None = None
    deadline_ms: int | None = None

    def validate(self):
        if not isinstance(self.kind, str) or self.kind not in KINDS or not valid_id(self.device_id):
            raise ProtocolError("invalid kind or device ID")
        if self.kind in ("command", "result", "management", "management_result"):
            if not isinstance(self.request_id, str) or not REQUEST_ID.fullmatch(self.request_id):
                raise ProtocolError("invalid request ID")
        elif self.request_id is not None:
            raise ProtocolError("unexpected request ID")
        if self.deadline_ms is not None and (
            self.kind != "command" or type(self.deadline_ms) is not int or not 0 < self.deadline_ms < 2**53
        ):
            raise ProtocolError("invalid command deadline")
        if not valid_payload(self.kind, self.payload):
            raise ProtocolError("invalid payload")


def encode(frame):
    frame.validate()
    envelope = {"v": VERSION, "type": frame.kind, "device_id": frame.device_id,
                "request_id": frame.request_id, "payload": frame.payload}
    if frame.deadline_ms is not None:
        envelope["deadline_ms"] = frame.deadline_ms
    data = json.dumps(envelope, ensure_ascii=True, separators=(",", ":"), allow_nan=False).encode("ascii") + b"\n"
    if len(data) > MAX_FRAME:
        raise ProtocolError("frame too large")
    return data


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ProtocolError("duplicate JSON field")
        result[key] = value
    return result


def decode(data):
    if len(data) > MAX_FRAME or not data.endswith(b"\n"):
        raise ProtocolError("invalid frame length or terminator")
    try:
        content = json.loads(data[:-1].decode("utf-8"), object_pairs_hook=unique_fields)
    except (ValueError, RecursionError) as error:
        raise ProtocolError("invalid JSON") from error
    base = ("v", "type", "device_id", "request_id", "payload")
    if not fields(content, base) and not fields(content, (*base, "deadline_ms")):
        raise ProtocolError("invalid envelope")
    if type(content["v"]) is not int or content["v"] != VERSION:
        raise ProtocolError("unsupported version")
    if "deadline_ms" in content and type(content["deadline_ms"]) is not int:
        raise ProtocolError("invalid command deadline")
    frame = Frame(content["type"], content["device_id"], content["payload"], content["request_id"], content.get("deadline_ms"))
    frame.validate()
    return frame


def error_result(request, error):
    kind = "management_result" if request.kind == "management" else "result"
    return Frame(kind, request.device_id, {"ok": False, "error": error}, request.request_id)


class Link:
    def __init__(self, reader, writer):
        self.reader, self.writer = reader, writer
        self.write_lock = asyncio.Lock()

    async def read(self):
        try:
            data = await asyncio.wait_for(self.reader.readuntil(b"\n"), READ_TIMEOUT)
        except (asyncio.IncompleteReadError, asyncio.LimitOverrunError) as error:
            raise ConnectionError("connection closed or frame limit exceeded") from error
        return decode(data)

    async def write(self, frame):
        data = encode(frame)
        async with self.write_lock:
            self.writer.write(data)
            await asyncio.wait_for(self.writer.drain(), READ_TIMEOUT)

    async def close(self):
        self.writer.close()
        try:
            await asyncio.wait_for(asyncio.shield(self.writer.wait_closed()), 1)
        except (OSError, asyncio.TimeoutError):
            self.writer.transport.abort()


async def handshake(link, local_role, local_id, remote_role, remote_id, *, initiator):
    local = Frame("hello", local_id, {"role": local_role})
    if initiator:
        await link.write(local)
    expected = Frame("hello", remote_id, {"role": remote_role})
    if await link.read() != expected:
        raise ProtocolError("unexpected peer role or ID")
    if not initiator:
        await link.write(local)


async def heartbeats(link, device_id):
    while True:
        await asyncio.sleep(HEARTBEAT_INTERVAL)
        await link.write(Frame("heartbeat", device_id, {}))


async def supervise(*coroutines):
    tasks = [asyncio.create_task(coroutine) for coroutine in coroutines]
    try:
        done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
