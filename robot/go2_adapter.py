"""Fixed GO2TOOLS mappings for the Jetson execution process (Python 3.8+)."""

import json
import math
import re
import subprocess
from pathlib import Path

from protocols.go2_onboard import FORBIDDEN_ACTIONS, MOTION_ACTIONS, MOTION_CHECKS, MOTION_METRICS, MOTION_TIMEOUT


class AdapterError(RuntimeError):
    """The request or GO2TOOLS result failed validation."""

    def __init__(self, message, *, code="sdk_unavailable", sdk_stopped=False):
        self.diagnostics = {}
        self.sdk_stopped = sdk_stopped
        super().__init__(message)
        self.code = code


class Go2Adapter:
    TOOLS = {
        "status": "go2-robot-state/build/robot_state",
        "get_pose": "go2-cur-pos/build/cur_pos",
        "posture": "go2-set-mode/build/set_mode",
        "move_relative": "go2-dis-move/build/dis_move",
        "stop": "stop-move",
    }
    MAX_RELATIVE_DISTANCE_M = 1.0
    MAX_TURN_DEG = 180.0
    PARAMS = {
        "status": set(), "get_pose": set(), "stand": set(), "crouch": set(), "stop": set(), "resume_motion": set(),
        **{action: set() for action in FORBIDDEN_ACTIONS},
        "move_relative": {"dx_m", "dy_m", "arrival_turn_deg"},
        "turn_in_place": {"angle_deg"},
        **{action: set() for action in (*MOTION_CHECKS, *MOTION_ACTIONS)},
    }

    def __init__(self, root, interface, *, run=subprocess.run, max_pose_age_ms=500):
        self.root = Path(root).resolve()
        self.interface = interface
        self.run = run
        self.max_pose_age_ms = max_pose_age_ms

    def _invoke(self, tool, *args, timeout=8):
        try:
            result = self.run(
                [str(self.root / self.TOOLS[tool]), *args],
                timeout=timeout, capture_output=True, text=True, check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise AdapterError("GO2TOOLS timed out", code="motion_timeout" if tool == "move_relative" else "sdk_unavailable") from error
        except (OSError, UnicodeError) as error:
            raise AdapterError("GO2TOOLS unavailable") from error
        if result.returncode != 0:
            controller_unavailable = tool == "get_pose" and any(
                line in ("POSITION available=0 reason=state_timeout",
                         "POSITION available=0 reason=state_stale")
                for line in result.stdout.splitlines()
            )
            code = "controller_unavailable" if controller_unavailable else "sdk_unavailable"
            sdk_stopped = False
            if tool == "move_relative":
                result_line = next((line for line in result.stdout.splitlines()
                                    if line.startswith("RESULT success=0 reason=")), "")
                sdk_stopped = "stop_ack=1" in result_line.split()
                normalized = result_line.lower()
                if "shared stop" in normalized:
                    code = "stop_latched"
                elif "posture outside limits" in normalized:
                    code = "motion_not_ready"
                elif "rotation stalled" in normalized or "rotation did not settle" in normalized:
                    code = "rotation_stalled"
                elif "forward motion stalled" in normalized or "direct motion stalled" in normalized:
                    code = "translation_stalled"
                elif "stalled" in normalized or "target position not reached" in normalized:
                    code = "motion_stalled"
                elif "timeout" in normalized:
                    code = "motion_timeout"
                elif result_line:
                    code = "motion_unconfirmed"
            failure = AdapterError("GO2TOOLS rejected the operation", code=code, sdk_stopped=sdk_stopped)
            if tool == "posture":
                try:
                    diagnostic = json.loads(self._record(result.stdout.splitlines(), "{"))
                except (ValueError, TypeError, AdapterError):
                    diagnostic = {}
                if type(diagnostic.get("rpc_rc")) is int:
                    failure.diagnostics["rpc_rc"] = diagnostic["rpc_rc"]
                if type(diagnostic.get("reason")) is str:
                    failure.diagnostics["sdk_reason"] = diagnostic["reason"][:160]
            if tool == "move_relative":
                remaining = []
                for line in result.stdout.splitlines():
                    if line.startswith(("DIRECT_SPORT remaining_m=", "FORWARD remaining_m=")):
                        try:
                            distance = float(line.split()[1].split("=")[1])
                        except (ValueError, IndexError):
                            continue
                        if math.isfinite(distance):
                            remaining.append(distance)
                if remaining:
                    failure.diagnostics.update(first_remaining_m=remaining[0], best_remaining_m=min(remaining),
                                               last_remaining_m=remaining[-1], sampled_updates=len(remaining))
                if result_line:
                    reason = re.fullmatch(r"RESULT success=0 reason=(.*?) dx_m=.*", result_line)
                    if reason:
                        failure.diagnostics["sdk_reason"] = reason[1][:160]
                for name, value in re.findall(
                        r"\b(dx_m|dy_m|total_angle_deg|actual_arrival_turn_deg|arrival_heading_change_deg|position_error_m|angle_error_deg)=([^\s]+)",
                        result_line):
                    try:
                        number = float(value)
                    except ValueError:
                        continue
                    if math.isfinite(number):
                        failure.diagnostics[name] = number
                for name, value in re.findall(r"\b(final_state_available|stop_ack)=([01])\b", result_line):
                    failure.diagnostics[name] = int(value)
            raise failure
        return result.stdout.splitlines()

    @staticmethod
    def _record(lines, prefix):
        records = [line for line in lines if line.startswith(prefix)]
        if not records:
            raise AdapterError("missing GO2TOOLS result")
        return records[-1]

    @classmethod
    def _json(cls, lines):
        try:
            record = json.loads(cls._record(lines, "{"))
            json.dumps(record, allow_nan=False)
        except (ValueError, TypeError) as error:
            raise AdapterError("invalid GO2TOOLS JSON") from error
        if record.get("ok") is not True:
            raise AdapterError("GO2TOOLS reported failure")
        return record

    @staticmethod
    def _number(value, limit):
        if type(value) not in (int, float) or not -limit <= value <= limit:
            raise AdapterError("invalid motion parameter")
        return float(value)

    def pose(self, *, timeout=8):
        line = self._record(self._invoke("get_pose", self.interface, timeout=timeout), "POSITION ")
        try:
            fields = dict(part.split("=", 1) for part in line.split()[1:])
            pose = {name: float(fields[name]) for name in (
                "x_m", "y_m", "z_m", "roll_deg", "pitch_deg", "yaw_deg",
                "vx_mps", "vy_mps", "vz_mps", "yaw_rate_radps", "state_age_ms",
            )}
            marker = int(fields["marker"])
        except (KeyError, ValueError) as error:
            raise AdapterError("invalid position result") from error
        if (fields.get("available") != "1" or not all(map(math.isfinite, pose.values()))
                or not 0 <= pose["state_age_ms"] <= self.max_pose_age_ms or marker < 0):
            raise AdapterError("position unavailable or stale", code="controller_unavailable")
        return dict(pose, marker=marker)

    def _ready_for_motion(self):
        ready = self._json(self._invoke("status", self.interface, "--timeout", "1.5", timeout=2))
        if ready.get("stop_latched") is True:
            raise AdapterError("Go2 stop is latched", code="stop_latched")
        if ready.get("ready_for_walk") is not True or ready.get("stationary") is not True:
            raise AdapterError("Go2 is not ready for a new movement", code="motion_not_ready")
        marker = ready.get("marker")
        age = ready.get("state_age_ms")
        if (type(marker) is not int or not 0 <= marker <= 0xffffffff
                or type(age) not in (int, float) or not 0 <= age <= self.max_pose_age_ms):
            raise AdapterError("movement telemetry missing or stale", code="controller_unavailable")
        return ready

    def execute(self, action, params):
        if not isinstance(action, str) or not isinstance(params, dict):
            raise AdapterError("invalid action request")
        if action not in self.PARAMS or set(params) != self.PARAMS[action]:
            raise AdapterError("action or parameters outside the adapter contract")
        if action == "get_pose":
            return self.pose(timeout=3)
        if action == "status":
            state = self._json(self._invoke(action, self.interface, timeout=3))
            if state.get("available") is not True:
                raise AdapterError("state unavailable")
            return state
        if action in ("stand", "crouch", *FORBIDDEN_ACTIONS):
            if action in FORBIDDEN_ACTIONS:
                self._ready_for_motion()
            posture = {"stand": "stand_up", "crouch": "stand_down"}.get(action, action)
            try:
                result = self._json(self._invoke("posture", self.interface, "--action", posture, "--timeout", "2", timeout=3))
            except AdapterError as error:
                if action in FORBIDDEN_ACTIONS and "rpc_rc" in error.diagnostics:
                    error.code = "motion_not_ready"
                raise
            if result.get("rpc_rc") != 0:
                error = AdapterError("posture RPC failed", code="motion_not_ready" if action in FORBIDDEN_ACTIONS else "sdk_unavailable")
                error.diagnostics["rpc_rc"] = result.get("rpc_rc")
                raise error
            return {"accepted": True}
        if action == "resume_motion":
            state = self.execute("status", {})
            if state.get("stationary") is not True or state.get("stop_latched") is not True:
                raise AdapterError("resume requires stationary Go2 and an active stop latch")
            line = self._record(self._invoke("stop", "--clear", timeout=2), "stop=")
            if not line.startswith("stop=0 "):
                raise AdapterError("stop latch was not cleared")
            return {"resumed": True}
        if action == "stop":
            line = self._record(self._invoke("stop", timeout=2), "stop=")
            if not line.startswith("stop=1 "):
                raise AdapterError("stop request failed")
            return {"stop_requested": True}
        if action in MOTION_CHECKS:
            dx, dy, angle = MOTION_CHECKS[action]
            marker = self.pose()["marker"]
            lines = self._invoke("move_relative", self.interface, str(dx), str(dy), str(angle),
                                 "--state-marker", str(marker), "--dry-run",
                                 "--direct", timeout=3.5)
            line = self._record(lines, "RESULT ")
            if not line.startswith("RESULT success=1 reason=dry run; no motion commands sent "):
                raise AdapterError("GO2TOOLS dry run did not confirm verification")
            return {"verified": True}
        if action in MOTION_ACTIONS:
            dx, dy, angle = MOTION_ACTIONS[action]
            self._ready_for_motion()
            self.stop_move()
            ready = self._ready_for_motion()
            marker = ready["marker"]
            try:
                outcome = self._move(dx, dy, angle, timeout=MOTION_TIMEOUT, marker=marker, direct=True)
                outcome.update(pre_motion_stop_acknowledged=True, state_marker=marker)
                outcome.update({k: ready[k] for k in ("mode", "gait_type", "motion_mode_rc")
                                if type(ready.get(k)) is int})
                outcome.update({k: ready[k] for k in ("motion_mode_form", "motion_mode_name")
                                if type(ready.get(k)) is str})
                if not outcome["stop_acknowledged"] or not outcome["final_state_available"]:
                    raise AdapterError("movement ended without verified final state and stop acknowledgement", code="motion_unconfirmed")
                if self._json(self._invoke("status", self.interface, "--timeout", "1.5", timeout=2)).get("stationary") is not True:
                    raise AdapterError("Go2 did not report a stationary final state", code="motion_unconfirmed")
                return dict(outcome, stationary=True)
            except AdapterError as error:
                error.diagnostics.update({k: ready[k] for k in ("mode", "gait_type", "marker", "motion_mode_rc")
                                          if type(ready.get(k)) is int})
                error.diagnostics.update({k: ready[k] for k in ("motion_mode_form", "motion_mode_name")
                                          if type(ready.get(k)) is str})
                stationary = False
                if error.sdk_stopped:
                    try:
                        state = self.execute("status", {})
                        age = state.get("state_age_ms")
                        stationary = (state.get("stationary") is True and type(age) in (int, float)
                                      and 0 <= age <= self.max_pose_age_ms)
                    except AdapterError:
                        pass
                if not stationary:
                    self.request_motion_stop()
                raise
        if action == "turn_in_place":
            dx = dy = 0.0
            angle = self._number(params["angle_deg"], self.MAX_TURN_DEG)
        else:
            dx = self._number(params["dx_m"], self.MAX_RELATIVE_DISTANCE_M)
            dy = self._number(params["dy_m"], self.MAX_RELATIVE_DISTANCE_M)
            angle = self._number(params["arrival_turn_deg"], self.MAX_TURN_DEG)
            if math.hypot(dx, dy) > self.MAX_RELATIVE_DISTANCE_M:
                raise AdapterError("relative displacement exceeds adapter limit")
        return self._move(dx, dy, angle, timeout=45)

    def _move(self, dx, dy, angle, *, timeout, marker=None, direct=False):
        if marker is None:
            marker = self.pose()["marker"]
        lines = self._invoke("move_relative", self.interface, str(dx), str(dy), str(angle),
                             "--state-marker", str(marker), *(("--direct",) if direct else ()), timeout=timeout)
        line = self._record(lines, "RESULT ")
        result = re.fullmatch(r"RESULT success=([01]) reason=(.*?) dx_m=(.*)", line)
        if not result or result[1] != "1":
            raise AdapterError("movement did not complete")
        fields = dict(part.split("=", 1) for part in ("dx_m=" + result[3]).split() if "=" in part)
        outcome = {"completed": True, "stop_acknowledged": fields.get("stop_ack") == "1",
                   "final_state_available": fields.get("final_state_available") == "1"}
        for name in MOTION_METRICS & set(fields):
            try:
                value = float(fields[name])
            except ValueError:
                continue
            if math.isfinite(value):
                outcome[name] = value
        return outcome

    def request_motion_stop(self):
        """Latch cancellation before requesting an independent SDK StopMove."""
        self.execute("stop", {})
        return self.stop_move()

    def stop_move(self):
        result = self._json(self._invoke("posture", self.interface, "--action", "stop_move",
                                        "--timeout", "2", timeout=3))
        if result.get("rpc_rc") != 0:
            raise AdapterError("SDK stop acknowledgement unavailable")
        return {"stop_requested": True, "stop_acknowledged": True}
