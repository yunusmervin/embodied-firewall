import json
import subprocess

import pytest

from robot.go2_adapter import AdapterError, Go2Adapter

POSE = (
    "POSITION available=1 x_m=1 y_m=2 z_m=.3 roll_deg=0 pitch_deg=0 yaw_deg=0 "
    "vx_mps=0 vy_mps=0 vz_mps=0 yaw_rate_radps=0 marker=100 state_age_ms=2"
)


def adapter(outputs, calls):
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 0, next(outputs), "")
    return Go2Adapter("/go2tools", "eth0", run=run)


def test_turn_uses_fresh_marker_and_fixed_command():
    calls = []
    go2 = adapter(iter([POSE, "RESULT success=1 reason=completed dx_m=0 stop_ack=1"]), calls)
    assert go2.execute("turn_in_place", {"angle_deg": -15}) == {
        "completed": True, "stop_acknowledged": True, "final_state_available": False, "dx_m": 0.0,
    }
    argv, options = calls[-1]
    assert argv[1:] == ["eth0", "0.0", "0.0", "-15.0", "--state-marker", "100"]
    assert options["timeout"] == 45


def test_stale_pose_prevents_movement():
    calls = []
    go2 = adapter(iter([POSE.replace("state_age_ms=2", "state_age_ms=501")]), calls)
    with pytest.raises(AdapterError, match="stale"):
        go2.execute("turn_in_place", {"angle_deg": 15})
    assert len(calls) == 1


@pytest.mark.parametrize("params", [{"x": .2}, {"angle_deg": True}, {"angle_deg": float("nan")}])
def test_invalid_request_never_runs_a_tool(params):
    calls = []
    with pytest.raises(AdapterError):
        adapter(iter([]), calls).execute("turn_in_place", params)
    assert not calls


def test_stop_request_does_not_report_stationary():
    go2 = adapter(iter(["stop=1 path=/tmp/stop"]), [])
    assert go2.execute("stop", {}) == {"stop_requested": True}


def test_timeout_is_mapped():
    options = {}
    def run(*args, **kwargs):
        options.update(kwargs)
        raise subprocess.TimeoutExpired("robot_state", kwargs["timeout"])
    with pytest.raises(AdapterError, match="timed out"):
        Go2Adapter("/go2tools", "eth0", run=run).execute("status", {})
    assert options["timeout"] == 3


def test_pose_timeout_fits_transport_budget():
    options = {}
    def run(*args, **kwargs):
        options.update(kwargs)
        raise subprocess.TimeoutExpired("cur_pos", kwargs["timeout"])
    with pytest.raises(AdapterError, match="timed out"):
        Go2Adapter("/go2tools", "eth0", run=run).execute("get_pose", {})
    assert options["timeout"] == 3


def test_posture_checks_rpc_result():
    go2 = adapter(iter(['SDK log\n{"ok":true,"rpc_rc":7}']), [])
    with pytest.raises(AdapterError, match="RPC"):
        go2.execute("stand", {})


def test_combined_displacement_is_rejected_before_state_read():
    calls = []
    go2 = adapter(iter([]), calls)
    with pytest.raises(AdapterError, match="displacement exceeds"):
        go2.execute("move_relative", {"dx_m": .8, "dy_m": .8, "arrival_turn_deg": 0})
    assert not calls


def test_relative_move_is_distinct_from_simulation_velocity():
    calls = []
    go2 = adapter(iter([POSE, "RESULT success=1 reason=completed dx_m=0.15 stop_ack=1"]), calls)
    assert go2.execute("move_relative", {"dx_m": .15, "dy_m": 0, "arrival_turn_deg": 0})["completed"]
    assert calls[-1][0][2:5] == ["0.15", "0.0", "0.0"]
    with pytest.raises(AdapterError, match="outside the adapter contract"):
        go2.execute("move", {"x": .15, "y": 0, "yaw": 0, "duration_ms": 900})
    assert len(calls) == 2


@pytest.mark.parametrize(("action", "mapping"), [("stand", "stand_up"), ("crouch", "stand_down")])
def test_posture_actions_use_fixed_sdk_action(action, mapping):
    calls = []
    assert adapter(iter(['{"ok":true,"rpc_rc":0}']), calls).execute(action, {}) == {"accepted": True}
    assert calls[0][0][1:] == ["eth0", "--action", mapping, "--timeout", "2"]


@pytest.mark.parametrize("action", ["stretch", "hello", "heart", "content", "front_jump", "sit", "front_pounce"])
def test_demo_actions_require_ready_and_use_fixed_sdk_action(action):
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    '{"ok":true,"rpc_rc":0}'])
    assert adapter(outputs, calls).execute(action, {}) == {"accepted": True}
    assert len(calls) == 2
    assert calls[1][0][1:] == ["eth0", "--action", action, "--timeout", "2"]


def test_heart_demo_rejects_stop_latch_before_sdk_action():
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":false,"stationary":true,"stop_latched":true,"marker":100,"state_age_ms":2}'])
    with pytest.raises(AdapterError, match="stop is latched"):
        adapter(outputs, calls).execute("heart", {})
    assert len(calls) == 1


@pytest.mark.parametrize(("action", "values"), [
    ("verify_forward", ("0.15", "0.0", "0.0")),
    ("verify_turn_left", ("0.0", "0.0", "15.0")),
    ("verify_turn_right", ("0.0", "0.0", "-15.0")),
])
def test_motion_verification_always_uses_fixed_parameters_and_dry_run(action, values):
    calls = []
    outputs = iter([POSE, "RESULT success=1 reason=dry run; no motion commands sent dx_m=0"])
    assert adapter(outputs, calls).execute(action, {}) == {"verified": True}
    assert tuple(calls[-1][0][2:5]) == values
    assert "--dry-run" in calls[-1][0]


def test_heart_rpc_rejection_is_reported_as_not_ready_with_diagnostic():
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    '{"ok":false,"rpc_rc":7104,"reason":"action_rejected"}'])

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 1 if "--action" in argv else 0, next(outputs), "")

    with pytest.raises(AdapterError) as error:
        Go2Adapter("/go2tools", "eth0", run=run).execute("heart", {})
    assert error.value.code == "motion_not_ready"
    assert error.value.diagnostics == {"rpc_rc": 7104, "sdk_reason": "action_rejected"}


def test_supervised_move_requires_stationary_telemetry():
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    '{"ok":true,"rpc_rc":0}',
                    '{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    "RESULT success=1 reason=completed dx_m=.15 stop_ack=1 final_state_available=1",
                    '{"ok":true,"stationary":false}', "stop=1 path=/tmp/stop",
                    '{"ok":true,"rpc_rc":0}'])
    with pytest.raises(AdapterError, match="stationary final state"):
        adapter(outputs, calls).execute("move_forward", {})
    assert "--direct" in calls[3][0]
    assert calls[-2][0][0].endswith("/stop-move")
    assert "stop_move" in calls[-1][0]


def test_resume_only_clears_stop_latch_when_stationary():
    calls = []
    outputs = iter(['{"ok":true,"available":true,"stationary":false,"stop_latched":true}'])
    with pytest.raises(AdapterError, match="stationary Go2"):
        adapter(outputs, calls).execute("resume_motion", {})
    assert len(calls) == 1
    calls.clear()
    outputs = iter(['{"ok":true,"available":true,"stationary":true,"stop_latched":true}', "stop=0 path=/tmp/stop"])
    assert adapter(outputs, calls).execute("resume_motion", {}) == {"resumed": True}
    assert calls[-1][0][-1] == "--clear"


def test_backward_preserves_heading_through_direct_translation():
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    '{"ok":true,"rpc_rc":0}',
                    '{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    "RESULT success=1 reason=completed dx_m=-.15 stop_ack=1 final_state_available=1",
                    '{"ok":true,"stationary":true}'])
    result = adapter(outputs, calls).execute("move_backward", {})
    argv, _ = calls[3]
    assert argv[2:5] == ["-0.5", "0.0", "0.0"]
    assert argv[-1] == "--direct"
    assert result["stationary"]


def test_sdk_stall_is_reported_without_unbounded_diagnostic_text():
    def run(argv, **kwargs):
        return subprocess.CompletedProcess(argv, 2, "RESULT success=0 reason=rotation stalled for 4s dx_m=0", "")
    go2 = Go2Adapter("/go2tools", "eth0", run=run)
    with pytest.raises(AdapterError) as error:
        go2._invoke("move_relative", "eth0")
    assert error.value.code == "rotation_stalled"


def test_backward_verification_is_direct_and_never_issues_motion():
    calls = []
    outputs = iter([POSE, "RESULT success=1 reason=dry run; no motion commands sent dx_m=0"])
    assert adapter(outputs, calls).execute("verify_backward", {}) == {"verified": True}
    assert calls[-1][0][2:5] == ["-0.15", "0.0", "0.0"]
    assert calls[-1][0][-2:] == ["--dry-run", "--direct"]


@pytest.mark.parametrize("final_state", [0, 1])
@pytest.mark.parametrize("stationary,age,expect_latch", [(False, 2, True), (True, 2, False), (True, 9999, True)])
def test_completed_sdk_stop_on_stall_requires_independent_stationary_state(final_state, stationary, age, expect_latch):
    calls = []
    status = json.dumps(dict(ok=True, available=True, stationary=stationary, state_age_ms=age))
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    '{"ok":true,"rpc_rc":0}',
                    '{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2,"motion_mode_rc":0,"motion_mode_form":"1","motion_mode_name":"normal"}',
                    f"RESULT success=0 reason=sport direct motion stalled for 6s dx_m=0 final_state_available={final_state} stop_ack=1",
                    status, "stop=1 path=/tmp/stop", '{"ok":true,"rpc_rc":0}'])

    def run(argv, **kwargs):
        calls.append(argv)
        return subprocess.CompletedProcess(argv, 2 if argv[0].endswith("/dis_move") else 0, next(outputs), "")

    with pytest.raises(AdapterError) as error:
        Go2Adapter("/go2tools", "eth0", run=run).execute("move_forward", {})
    assert error.value.code == "translation_stalled"
    assert error.value.diagnostics["motion_mode_name"] == "normal"
    assert sum(cmd[0].endswith("/stop-move") for cmd in calls) == int(expect_latch)

def test_sdk_final_check_failure_is_motion_unconfirmed_not_tool_unavailable():
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    '{"ok":true,"rpc_rc":0}',
                    '{"ok":true,"ready_for_walk":true,"stationary":true,"marker":100,"state_age_ms":2}',
                    "RESULT success=0 reason=final pose/stop check failed dx_m=0.01 dy_m=0.02 total_angle_deg=-19.2 actual_arrival_turn_deg=-19.2 arrival_heading_change_deg=0 position_error_m=0.03 angle_error_deg=4.2 arrival_phase_started=1 final_state_available=1 stop_ack=1",
                    '{"ok":true,"available":true,"stationary":true,"state_age_ms":2}'])
    def run(argv, **kwargs):
        calls.append((argv, kwargs))
        return subprocess.CompletedProcess(argv, 2 if argv[0].endswith("/dis_move") else 0, next(outputs), "")

    with pytest.raises(AdapterError) as error:
        Go2Adapter("/go2tools", "eth0", run=run).execute("turn_right", {})
    assert error.value.code == "motion_unconfirmed"
    assert error.value.diagnostics["sdk_reason"] == "final pose/stop check failed"
    assert error.value.diagnostics["total_angle_deg"] == -19.2
    assert error.value.diagnostics["angle_error_deg"] == 4.2
    assert not any(cmd[0][0].endswith("/stop-move") for cmd in calls)


@pytest.mark.parametrize("action", ["move_forward", "move_backward", "turn_left", "turn_right"])
def test_fixed_motion_uses_fresh_status_marker_without_second_pose_process(action):
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"marker":101,"state_age_ms":3}',
                    '{"ok":true,"rpc_rc":0}',
                    '{"ok":true,"ready_for_walk":true,"stationary":true,"marker":101,"state_age_ms":3}',
                    "RESULT success=1 reason=completed dx_m=0 stop_ack=1 final_state_available=1",
                    '{"ok":true,"stationary":true}'])
    assert adapter(outputs, calls).execute(action, {})["completed"]
    assert len(calls) == 5
    assert calls[1][0][-4:-2] == ["--action", "stop_move"]
    assert calls[3][0][-3:] == ["--state-marker", "101", "--direct"]


def test_stale_motion_sample_rejected_before_launch():
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"marker":101,"state_age_ms":501}'])
    with pytest.raises(AdapterError, match="stale"):
        adapter(outputs, calls).execute("turn_left", {})
    assert len(calls) == 1


def test_first_forward_re_readies_after_sdk_stop_and_uses_refreshed_marker():
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"state_age_ms":2,"marker":1002}',
                    '{"ok":true,"rpc_rc":0}',
                    '{"ok":true,"ready_for_walk":true,"stationary":true,"state_age_ms":2,"marker":100}',
                    "RESULT success=1 reason=completed dx_m=.5 dy_m=0 position_error_m=.01 stop_ack=1 final_state_available=1",
                    '{"ok":true,"stationary":true}'])
    result = adapter(outputs, calls).execute("move_forward", {})
    assert result["completed"] and result["pre_motion_stop_acknowledged"]
    assert result["state_marker"] == 100
    assert result["dx_m"] == .5 and result["dy_m"] == 0 and result["position_error_m"] == .01
    assert result["stationary"]
    assert len(calls) == 5
    assert calls[1][0][-4:-2] == ["--action", "stop_move"]
    assert calls[3][0][0].endswith("/dis_move")
    assert calls[3][0][2:] == ["0.5", "0.0", "0.0", "--state-marker", "100", "--direct"]
    assert sum(call[0][0].endswith("/dis_move") for call in calls) == 1


def test_unacknowledged_pre_move_stop_prevents_displacement():
    calls = []
    outputs = iter(['{"ok":true,"ready_for_walk":true,"stationary":true,"state_age_ms":2,"marker":1002}',
                    '{"ok":true,"rpc_rc":7}'])
    with pytest.raises(AdapterError, match="stop acknowledgement"):
        adapter(outputs, calls).execute("move_forward", {})
    assert len(calls) == 2
    assert not any(call[0][0].endswith("/dis_move") for call in calls)
