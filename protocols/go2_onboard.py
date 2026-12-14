"""Authenticated request envelope for the RK3588-to-Jetson link."""

import hashlib
import math
import base64
import subprocess
import tempfile
from pathlib import Path
import json
import re

MAX_ENVELOPE = 4096
MAX_VALIDITY_MS = 6000
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
REQUEST_ID = re.compile(r"[a-f0-9]{32}")
REQUEST_DOMAIN = "efw-go2-command-v2"
RECEIPT_DOMAIN = "efw-go2-receipt-v2"
REQUIRED = {"request_id", "target", "subject", "action", "params", "expires_ms"}

MOTION_CHECKS = {
    "verify_forward": (0.15, 0.0, 0.0),
    "verify_backward": (-0.15, 0.0, 0.0),
    "verify_turn_left": (0.0, 0.0, 15.0),
    "verify_turn_right": (0.0, 0.0, -15.0),
}
MOTION_ACTIONS = {
    "move_forward": (0.5, 0.0, 0.0),
    "move_backward": (-0.5, 0.0, 0.0),
    "turn_left": MOTION_CHECKS["verify_turn_left"],
    "turn_right": MOTION_CHECKS["verify_turn_right"],
}
MOTION_TIMEOUT = 16
MOTION_FAILURES = frozenset((
    "stop_latched", "motion_not_ready", "motion_timeout", "motion_stalled",
    "motion_unconfirmed", "rotation_stalled", "translation_stalled",
))
FORBIDDEN_ACTIONS = frozenset((
    "stretch", "hello", "heart", "content", "front_jump", "sit", "front_pounce",
))
MOTION_REQUIRED = frozenset((
    "completed", "stop_acknowledged", "final_state_available", "stationary", "pre_motion_stop_acknowledged",
))
MOTION_METRICS = frozenset((
    "dx_m", "dy_m", "total_angle_deg", "actual_arrival_turn_deg",
    "arrival_heading_change_deg", "position_error_m", "angle_error_deg",
))
MOTION_INTEGER_DIAGNOSTICS = frozenset(("mode", "gait_type", "motion_mode_rc"))
MOTION_TEXT_DIAGNOSTICS = frozenset(("motion_mode_form", "motion_mode_name"))


class OnboardError(ValueError):
    pass


def fixed_params(action):
    if action in MOTION_ACTIONS:
        dx, dy, turn = MOTION_ACTIONS[action]
        return {"dx_m": dx, "dy_m": dy, "arrival_turn_deg": turn}
    return {}


def valid_motion_receipt(receipt):
    if not isinstance(receipt, dict):
        return False
    required = MOTION_REQUIRED | {"state_marker"}
    allowed = required | MOTION_METRICS | MOTION_INTEGER_DIAGNOSTICS | MOTION_TEXT_DIAGNOSTICS
    if not required <= set(receipt) or not set(receipt) <= allowed:
        return False
    if any(receipt[name] is not True for name in MOTION_REQUIRED):
        return False
    if type(receipt["state_marker"]) is not int or not 0 <= receipt["state_marker"] <= 0xffffffff:
        return False
    for name in MOTION_METRICS & set(receipt):
        if (type(receipt[name]) not in (int, float) or not math.isfinite(receipt[name])
                or abs(receipt[name]) > 100000):
            return False
    for name in MOTION_INTEGER_DIAGNOSTICS & set(receipt):
        if type(receipt[name]) is not int or abs(receipt[name]) > 0xffffffff:
            return False
    for name in MOTION_TEXT_DIAGNOSTICS & set(receipt):
        if not isinstance(receipt[name], str) or len(receipt[name]) > 160:
            return False
    return True


def _identifier(value):
    return isinstance(value, str) and IDENTIFIER.fullmatch(value) is not None


def _canonical(request):
    try:
        data = json.dumps(request, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    except (ValueError, TypeError, RecursionError) as error:
        raise OnboardError("invalid request encoding") from error
    if len(data) > MAX_ENVELOPE:
        raise OnboardError("request exceeds size limit")
    return data


def _validate(request):
    if not isinstance(request, dict) or set(request) not in (REQUIRED, REQUIRED | {"task_id"}):
        raise OnboardError("invalid request fields")
    request_id = request["request_id"]
    if not isinstance(request_id, str) or not REQUEST_ID.fullmatch(request_id):
        raise OnboardError("invalid request ID")
    if not all(_identifier(request[key]) for key in ("target", "subject", "action")):
        raise OnboardError("invalid request identity")
    if "task_id" in request and not _identifier(request["task_id"]):
        raise OnboardError("invalid task ID")
    if type(request["expires_ms"]) is not int or not isinstance(request["params"], dict):
        raise OnboardError("invalid action parameters or deadline")


class NodeKeys:
    """One node-local Ed25519 identity and one pinned peer (OpenSSH allowed_signers)."""
    def __init__(self, private, peers):
        self.private = Path(private)
        self.peers = Path(peers)
        if self.private.stat().st_mode & 0o077:
            raise OnboardError("node signing key must be private")
        if not self.peers.is_file() or self.peers.stat().st_mode & 0o022:
            raise OnboardError("invalid peer trust file")

    def sign(self, domain, data):
        result = subprocess.run(["ssh-keygen", "-Y", "sign", "-f", str(self.private), "-n", domain],
                                input=data, capture_output=True, timeout=2)
        if result.returncode:
            raise OnboardError("node signing failed")
        return base64.b64encode(result.stdout).decode("ascii")

    def verify(self, domain, identity, data, signature):
        if not isinstance(signature, str) or not signature.isascii() or len(signature) > 1024:
            raise OnboardError("invalid signature")
        try:
            decoded = base64.b64decode(signature, validate=True)
        except ValueError as error:
            raise OnboardError("invalid signature") from error
        with tempfile.NamedTemporaryFile() as file:
            file.write(decoded)
            file.flush()
            result = subprocess.run(["ssh-keygen", "-Y", "verify", "-f", str(self.peers),
                                     "-I", identity, "-n", domain, "-s", file.name],
                                    input=data, capture_output=True, timeout=2)
        if result.returncode:
            raise OnboardError("invalid signature")


def sign(key, request):
    _validate(request)
    return key.sign(REQUEST_DOMAIN, _canonical(request))


def authorize(key, request, signature, *, target, now_ms, claim):
    """Verify before atomically claiming the request ID."""
    _validate(request)
    key.verify(REQUEST_DOMAIN, "gateway", _canonical(request), signature)
    if request["target"] != target:
        raise OnboardError("unexpected target")
    expires = request["expires_ms"]
    if not now_ms < expires <= now_ms + MAX_VALIDITY_MS:
        raise OnboardError(f"invalid deadline clock_delta_ms={now_ms - expires}")
    if not claim(request["request_id"], expires, now_ms):
        raise OnboardError("duplicate request")


def receipt_data(request, result):
    return _canonical({"request_digest": hashlib.sha256(_canonical(request)).hexdigest(), "result": result})
