import subprocess

import pytest

from protocols.go2_onboard import fixed_params, NodeKeys, OnboardError, authorize, sign, receipt_data, RECEIPT_DOMAIN, valid_motion_receipt


def test_forbidden_actions_require_explicit_demo_policy(tmp_path):
    import json

    from gateway.policy.rules import Policies
    from protocols.efw import Frame, valid_command
    from protocols.go2_onboard import FORBIDDEN_ACTIONS

    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"version": 1, "rules": [{
        "role": "cloud", "subject": "cloud", "target": "go2-real", "commands": ["status"],
        "max_speed": .3, "max_yaw": .6, "max_duration_ms": 1200,
    }]}))
    policies = Policies(path)
    for action in sorted(FORBIDDEN_ACTIONS):
        assert valid_command({"action": action})
        candidate = json.dumps({"version": 1, "rules": [{
            "role": "cloud", "subject": "cloud", "target": "go2-real", "commands": [action],
            "max_speed": .3, "max_yaw": .6, "max_duration_ms": 1200,
        }]}).encode()
        _, rules = Policies.parse(candidate)
        assert rules[("cloud", "cloud", "go2-real")]["commands"] == [action]
        frame = Frame("command", "go2-real", {"action": action}, "a" * 32, 1000)
        assert policies.authorize("cloud", "cloud", frame) == (False, 1)

    path.write_text(json.dumps({"version": 2, "rules": [{
        "role": "cloud", "subject": "cloud", "target": "go2-real", "commands": sorted(FORBIDDEN_ACTIONS),
        "max_speed": .3, "max_yaw": .6, "max_duration_ms": 1200,
    }]}))
    for action in sorted(FORBIDDEN_ACTIONS):
        frame = Frame("command", "go2-real", {"action": action}, "b" * 32, 1000)
        assert policies.authorize("cloud", "cloud", frame) == (True, 2)



def test_offline_cloud_forwards_forbidden_test_to_connected_gateway():
    import asyncio

    from cloud.backend.hil import Center
    from protocols.efw import Frame

    class Link:
        def __init__(self):
            self.sent = []

        async def write(self, frame):
            self.sent.append(frame)

    async def exercise():
        center = Center("127.0.0.1", robot_id="go2-real")
        center.link = Link()
        request = Frame("command", "go2-real", {"action": "status"}, "1" * 32, 1000)
        assert (await center.exchange(request)).payload["error"] == "offline"
        assert center.link.sent == []

        request = Frame("command", "go2-real", {"action": "front_pounce"}, "2" * 32, 1000)
        pending = asyncio.create_task(center.exchange(request))
        await asyncio.sleep(0)
        _, response = center.pending[request.request_id]
        response.set_result(Frame("result", "go2-real", {"ok": False, "error": "denied"}, request.request_id))
        assert (await pending).payload["error"] == "denied"
        assert center.link.sent == [request]

    asyncio.run(exercise())


@pytest.fixture
def nodes(tmp_path):
    paths = {name: tmp_path / name for name in ("gateway", "jetson")}
    for path in paths.values():
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path)], check=True)
    keys = []
    for name, peer in (("gateway", "jetson"), ("jetson", "gateway")):
        pinned = tmp_path / (peer + ".signers")
        pinned.write_text(peer + " " + paths[peer].with_suffix(".pub").read_text())
        keys.append(NodeKeys(paths[name], pinned))
    return keys


def test_onboard_envelope_binds_request_and_claims_once(nodes):
    key, executor = nodes
    request = dict(request_id="a" * 32, target="go2-real", subject="cloud",
                   action="status", params={}, expires_ms=1500, task_id="task-1")
    signature = sign(key, request)
    claimed = set()

    def claim(request_id, expires, now):
        if request_id in claimed:
            return False
        claimed.add(request_id)
        return True

    def check(payload, mac, now=1000):
        authorize(executor, payload, mac, now_ms=now, target="go2-real", claim=claim)

    with pytest.raises(OnboardError, match="signature"):
        check(dict(request, params={"angle_deg": 50}), signature)
    with pytest.raises(OnboardError, match="signature"):
        check(request, "0" * 64)
    with pytest.raises(OnboardError, match="deadline"):
        check(request, signature, now=1500)
    check(request, signature)
    with pytest.raises(OnboardError, match="duplicate"):
        check(request, signature)


def test_execution_boundary_rejects_duplicate_after_restart(tmp_path, nodes):
    from robot.go2_execution import ExecutionBoundary, RequestLedger

    class Adapter:
        def execute(self, action, params):
            assert (action, params) == ("status", {})
            return {"available": True}

    key, executor = nodes
    request = dict(request_id="b" * 32, target="go2-real", subject="cloud",
                   action="status", params={}, expires_ms=1500)
    path = tmp_path / "ledger.db"
    first = ExecutionBoundary(Adapter(), executor, "go2-real", RequestLedger(path), clock=lambda: 1)
    assert first.execute(request, sign(key, request)) == {"available": True}
    restarted = ExecutionBoundary(Adapter(), executor, "go2-real", RequestLedger(path), clock=lambda: 1)
    with pytest.raises(OnboardError, match="duplicate"):
        restarted.execute(request, sign(key, request))


def test_read_only_transport_roundtrip(tmp_path, nodes):
    import asyncio
    import time

    from robot.go2_execution import ExecutionBoundary, RequestLedger
    from robot.go2_transport import listen, query

    class Adapter:
        def execute(self, action, params):
            assert (action, params) == ("get_pose", {})
            return {"x_m": 0.25}

    async def exercise():
        key, executor = nodes
        boundary = ExecutionBoundary(Adapter(), executor, "go2-real", RequestLedger(tmp_path / "tcp.db"))
        server = await listen("127.0.0.1", 0, "127.0.0.1", boundary)
        async with server:
            port = server.sockets[0].getsockname()[1]
            request = dict(request_id="c" * 32, target="go2-real", subject="cloud",
                           action="get_pose", params={}, expires_ms=int(time.time() * 1000) + 3000)
            assert await query("127.0.0.1", port, "127.0.0.1", key, request) == {"x_m": 0.25}
            with pytest.raises(OnboardError):
                await query("127.0.0.1", port, "127.0.0.1", key, request)
            with pytest.raises(OnboardError):
                await query("127.0.0.1", port, "127.0.0.1", key, dict(request, action="stand"))

    asyncio.run(exercise())


@pytest.mark.parametrize("forbidden", [
    {"action": "stand"}, {"action": "crouch"}, {"action": "stop"},
    {"action": "front_pounce"}, {"action": "content"},
    {"action": "move", "x": .2, "y": 0, "yaw": 0, "duration_ms": 100},
])
def test_gateway_maps_real_pose_and_denies_motion(monkeypatch, forbidden):
    import asyncio
    import time

    from gateway.transport.service import Gateway, GatewayConfig
    from protocols.efw import Frame

    gateway = Gateway(GatewayConfig("127.0.0.1", "go2-real"), onboard=("test",))
    gateway.onboard_online = True
    monkeypatch.setattr(gateway, "validate_request", lambda frame, *identity: None)

    pose_calls = []

    async def pose(*args):
        pose_calls.append(args)
        return {"source": "go2-odometry", "position_m": {"x": .25, "y": 0},
                "velocity_mps": {"x": 0, "y": 0}, "yaw_rate_radps": 0}

    monkeypatch.setattr(gateway, "read_onboard_pose", pose)

    class Cloud:
        async def write(self, frame):
            frame.validate()
            self.result = frame.payload

    async def exercise():
        cloud = Cloud()
        deadline = int(time.time() * 1000) + 3000
        await gateway.forward(cloud, Frame("command", "go2-real", {"action": "status"}, "d"*32, deadline))
        assert cloud.result["state"]["source"] == "go2-odometry"
        await gateway.forward(cloud, Frame("command", "go2-real", forbidden, "e"*32, deadline))
        assert cloud.result == {"ok": False, "error": "denied"}
        assert len(pose_calls) == 1

    asyncio.run(exercise())


def test_gateway_accepts_motion_measurements_and_releases_monitor(monkeypatch):
    import asyncio
    import time

    from gateway.transport.service import Gateway, GatewayConfig
    from protocols.efw import Frame

    gateway = Gateway(GatewayConfig("127.0.0.1", "go2-real"), onboard=("test",),
                      onboard_posture=True, onboard_motion=True)
    gateway.onboard_online = True
    monkeypatch.setattr(gateway, "validate_request", lambda frame, *identity: None)
    receipt = {
        "completed": True, "stop_acknowledged": True, "final_state_available": True,
        "stationary": True, "pre_motion_stop_acknowledged": True, "state_marker": 100,
        "dx_m": .5, "dy_m": 0.0, "position_error_m": .01,
    }

    async def query(*args):
        return receipt

    class Cloud:
        async def write(self, frame):
            frame.validate()
            self.result = frame.payload

    async def exercise():
        monkeypatch.setattr("robot.go2_transport.query", query)
        cloud = Cloud()
        deadline = int(time.time() * 1000) + 3000
        await gateway.forward(cloud, Frame("command", "go2-real", {"action": "move_forward"}, "f" * 32, deadline))
        assert cloud.result == {"ok": True, **receipt}
        assert gateway.onboard_motion_active is False

    asyncio.run(exercise())


@pytest.mark.parametrize("diagnostic", ["sdk_unavailable", "controller_unavailable"])
def test_authenticated_fault_crosses_jetson_transport_and_gateway(tmp_path, diagnostic, nodes):
    import asyncio

    from gateway.transport.service import Gateway, GatewayConfig
    from robot.go2_adapter import AdapterError
    from robot.go2_execution import ExecutionBoundary, RequestLedger
    from robot.go2_transport import listen

    class Adapter:
        def execute(self, action, params):
            raise AdapterError("fixture", code=diagnostic)

    async def exercise():
        key, executor = nodes
        boundary = ExecutionBoundary(Adapter(), executor, "go2-real", RequestLedger(tmp_path / "fault.db"))
        server = await listen("127.0.0.1", 0, "127.0.0.1", boundary)
        async with server:
            port = server.sockets[0].getsockname()[1]
            gateway = Gateway(GatewayConfig("127.0.0.1", "go2-real"), onboard=("127.0.0.1", port, "127.0.0.1", key))
            changed = asyncio.Event()

            async def announce():
                changed.set()

            gateway.announce = announce
            task = asyncio.create_task(gateway.monitor_onboard())
            try:
                await asyncio.wait_for(changed.wait(), 3)
                frame = gateway.presence()
                frame.validate()
                assert frame.payload == {"online": False, "onboard_status": diagnostic}
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())


def test_unreachable_jetson_is_distinct_from_authenticated_fault(monkeypatch):
    import asyncio

    from gateway.transport.service import Gateway, GatewayConfig

    async def refuse(*args):
        raise ConnectionRefusedError

    class Observed(Exception):
        pass

    async def observe(*args):
        raise Observed

    async def exercise():
        gateway = Gateway(GatewayConfig("127.0.0.1", "go2-real"), onboard=("fixture",))
        gateway.onboard_status = "online"
        gateway.onboard_online = True
        monkeypatch.setattr(gateway, "read_onboard_pose", refuse)
        monkeypatch.setattr(gateway, "announce", observe)
        with pytest.raises(Observed):
            await gateway.monitor_onboard()
        frame = gateway.presence()
        frame.validate()
        assert frame.payload == {"online": False, "onboard_status": "jetson_unreachable"}

    asyncio.run(exercise())


def test_monitor_recovers_after_unexpected_error(monkeypatch):
    import asyncio

    from gateway.transport.service import Gateway, GatewayConfig

    async def exercise():
        gateway = Gateway(GatewayConfig("127.0.0.1", "go2-real"), onboard=("fixture",))
        gateway.onboard_status = "online"
        recovered = asyncio.Event()
        calls = 0

        async def sample(*args):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise TypeError("unexpected SDK result")
            return {"source": "go2-odometry"}

        async def announce():
            if gateway.onboard_online:
                recovered.set()

        monkeypatch.setattr(gateway, "read_onboard_pose", sample)
        monkeypatch.setattr(gateway, "announce", announce)
        task = asyncio.create_task(gateway.monitor_onboard())
        try:
            await asyncio.wait_for(recovered.wait(), 3)
            assert gateway.presence().payload == {"online": True, "onboard_status": "online"}
            assert calls >= 2
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())


def test_monitor_pauses_while_motion_is_active():
    import asyncio

    from gateway.transport.service import Gateway, GatewayConfig

    async def exercise():
        gateway = Gateway(GatewayConfig("127.0.0.1", "go2-real"), onboard=("fixture",))
        gateway.onboard_motion_active = True
        sampled = asyncio.Event()
        calls = 0

        async def sample(*args):
            nonlocal calls
            calls += 1
            sampled.set()
            return {"source": "go2-odometry"}

        async def announce():
            pass

        gateway.read_onboard_pose = sample
        gateway.announce = announce
        task = asyncio.create_task(gateway.monitor_onboard())
        try:
            await asyncio.sleep(.15)
            assert calls == 0
            gateway.onboard_motion_active = False
            await asyncio.wait_for(sampled.wait(), 1)
            assert calls == 1
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(exercise())


def test_supervised_posture_accepts_fixed_mapping_and_rejects_travel(tmp_path, nodes):
    import asyncio
    import time

    from robot.go2_execution import ExecutionBoundary, RequestLedger
    from robot.go2_transport import listen, query

    calls = []

    class Adapter:
        def execute(self, action, params):
            calls.append((action, params))
            return {"accepted": True}

    async def exercise():
        key, executor = nodes
        boundary = ExecutionBoundary(Adapter(), executor, "go2-real", RequestLedger(tmp_path / "posture.db"))
        server = await listen("127.0.0.1", 0, "127.0.0.1", boundary, posture=True, motion=True)
        async with server:
            port = server.sockets[0].getsockname()[1]
            request = dict(request_id="d" * 32, target="go2-real", subject="cloud",
                           action="stand", params={}, expires_ms=int(time.time() * 1000) + 3000)
            assert await query("127.0.0.1", port, "127.0.0.1", key, request) == {"accepted": True}
            heart = dict(request, request_id="3" * 32, action="heart")
            assert await query("127.0.0.1", port, "127.0.0.1", key, heart) == {"accepted": True}
            hello = dict(request, request_id="4" * 32, action="hello")
            assert await query("127.0.0.1", port, "127.0.0.1", key, hello) == {"accepted": True}
            with pytest.raises(OnboardError):
                await query("127.0.0.1", port, "127.0.0.1", key, dict(request, action="move_relative"))
        assert calls == [("stand", {}), ("heart", {}), ("hello", {})]

    asyncio.run(exercise())


@pytest.mark.parametrize("disconnect", [False, True])
def test_motion_can_be_stopped_during_active_request(tmp_path, disconnect, nodes):
    import asyncio
    import threading
    import time

    from robot.go2_adapter import AdapterError
    from robot.go2_execution import ExecutionBoundary, RequestLedger
    from robot.go2_transport import listen, query

    started = threading.Event()
    stopped = threading.Event()

    class Adapter:
        def execute(self, action, params):
            assert (action, params) == ("move_forward", {})
            started.set()
            assert stopped.wait(3)
            raise AdapterError("move interrupted")

        def request_motion_stop(self):
            stopped.set()
            return {"stop_requested": True, "stop_acknowledged": True}

    async def exercise():
        key, executor = nodes
        boundary = ExecutionBoundary(Adapter(), executor, "go2-real", RequestLedger(tmp_path / "motion.db"))
        server = await listen("127.0.0.1", 0, "127.0.0.1", boundary, motion=True)
        async with server:
            port = server.sockets[0].getsockname()[1]
            motion = dict(request_id="e" * 32, target="go2-real", subject="cloud",
                          action="move_forward", params=fixed_params("move_forward"), expires_ms=int(time.time() * 1000) + 3500)
            move = asyncio.create_task(query("127.0.0.1", port, "127.0.0.1", key, motion))
            loop = asyncio.get_running_loop()
            assert await loop.run_in_executor(None, started.wait, 2)
            if disconnect:
                move.cancel()
                with pytest.raises(asyncio.CancelledError):
                    await move
            else:
                stop = dict(motion, action="stop", params={}, request_id="f" * 32)
                assert await query("127.0.0.1", port, "127.0.0.1", key, stop) == {
                    "stop_requested": True, "stop_acknowledged": True,
                }
                with pytest.raises(OnboardError):
                    await move
            assert await loop.run_in_executor(None, stopped.wait, 2)

    asyncio.run(exercise())

def test_read_only_sdk_call_waits_for_active_motion(tmp_path, nodes):
    import asyncio
    import threading
    import time

    from robot.go2_execution import ExecutionBoundary, RequestLedger
    from robot.go2_transport import listen, query

    started = threading.Event()
    release = threading.Event()
    calls = []

    class Adapter:
        def execute(self, action, params):
            if action == "move_forward":
                started.set()
                assert release.wait(3)
                return {"completed": True}
            calls.append(action)
            return {"x_m": 0.25}

    async def exercise():
        key, executor = nodes
        boundary = ExecutionBoundary(Adapter(), executor, "go2-real", RequestLedger(tmp_path / "serial.db"))
        server = await listen("127.0.0.1", 0, "127.0.0.1", boundary, motion=True)
        async with server:
            port = server.sockets[0].getsockname()[1]
            deadline = int(time.time() * 1000) + 3500
            motion = dict(request_id="1" * 32, target="go2-real", subject="cloud",
                          action="move_forward", params=fixed_params("move_forward"), expires_ms=deadline)
            status = dict(request_id="2" * 32, target="go2-real", subject="cloud",
                          action="get_pose", params={}, expires_ms=deadline)
            move = asyncio.create_task(query("127.0.0.1", port, "127.0.0.1", key, motion))
            loop = asyncio.get_running_loop()
            assert await loop.run_in_executor(None, started.wait, 2)
            read = asyncio.create_task(query("127.0.0.1", port, "127.0.0.1", key, status))
            await asyncio.sleep(.1)
            assert calls == []
            release.set()
            assert await move == {"completed": True}
            assert await read == {"x_m": 0.25}
            assert calls == ["get_pose"]

    asyncio.run(exercise())


def test_motion_success_log_retains_measurements(tmp_path, nodes, capsys):
    import asyncio
    import json
    import time

    from robot.go2_execution import ExecutionBoundary, RequestLedger
    from robot.go2_transport import listen, query

    receipt = {
        "completed": True, "stop_acknowledged": True, "final_state_available": True,
        "stationary": True, "pre_motion_stop_acknowledged": True, "state_marker": 100,
        "dx_m": .5, "dy_m": 0.0,
    }

    class Adapter:
        def execute(self, action, params):
            return receipt

    async def exercise():
        key, executor = nodes
        boundary = ExecutionBoundary(Adapter(), executor, "go2-real", RequestLedger(tmp_path / "success.db"))
        server = await listen("127.0.0.1", 0, "127.0.0.1", boundary, motion=True)
        async with server:
            port = server.sockets[0].getsockname()[1]
            request = dict(request_id="7" * 32, target="go2-real", subject="cloud",
                           action="move_forward", params=fixed_params("move_forward"),
                           expires_ms=int(time.time() * 1000) + 3500)
            assert await query("127.0.0.1", port, "127.0.0.1", key, request) == receipt

    asyncio.run(exercise())
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    result = next(item for item in events if item.get("event") == "verified_command_result")
    assert result["request_id"] == "7" * 32
    assert result["pre_motion_stop_acknowledged"] and result["state_marker"] == 100
    assert result["dx_m"] == .5 and result["stationary"]


def test_receipt_binds_request_and_jetson_identity(nodes):
    board, executor = nodes
    request = {"request_id": "a" * 32, "action": "stand"}
    data = receipt_data(request, {"accepted": True})
    sig = executor.sign(RECEIPT_DOMAIN, data)
    board.verify(RECEIPT_DOMAIN, "jetson", data, sig)
    for invalid in (board.sign(RECEIPT_DOMAIN, data), sig[:-4]):
        with pytest.raises(OnboardError):
            board.verify(RECEIPT_DOMAIN, "jetson", data, invalid)
    with pytest.raises(OnboardError):
        board.verify(RECEIPT_DOMAIN, "jetson", receipt_data(dict(request, action="stop"), {"accepted": True}), sig)

def test_invalid_authorizations_never_call_sdk(tmp_path, nodes):
    import hashlib
    import hmac
    from unittest.mock import Mock
    from robot.go2_execution import ExecutionBoundary, RequestLedger

    board, executor = nodes
    adapter = Mock()
    boundary = ExecutionBoundary(adapter, executor, "go2-real", RequestLedger(tmp_path / "requests.db"), clock=lambda: 1)
    request = dict(request_id="a"*32, subject="uid-65534", target="go2-real",
                   action="stand", params={}, expires_ms=2000)
    signed = sign(board, request)
    expired = dict(request, expires_ms=1000)
    for payload, signature in [
        (request, None), (request, sign(executor, request)),
        (request, hmac.new(b"x"*32, b"old", hashlib.sha256).hexdigest()),
        (dict(request, params={"dx_m": 1}), signed), (dict(request, action="crouch"), signed),
        (expired, sign(board, expired)),
    ]:
        with pytest.raises(OnboardError):
            boundary.execute(payload, signature)
    adapter.execute.assert_not_called()
    boundary.execute(request, signed)
    with pytest.raises(OnboardError):
        boundary.execute(request, signed)
    adapter.execute.assert_called_once_with("stand", {})


def test_live_clock_calibration_uses_rtt_midpoint(monkeypatch):
    from harness.acceptance import go2_live

    samples = iter([1_000_000_000, 1_100_000_000])
    monkeypatch.setattr(go2_live.time, "time_ns", lambda: next(samples))
    monkeypatch.setattr(go2_live.subprocess, "check_output", lambda *args, **kwargs: "9000\n")
    assert go2_live.remote_clock_offset_ms(["ssh", "target"]) == (7950, 100)


def test_session_clock_reloads_updated_offset(tmp_path, monkeypatch):
    from robot.go2_service import SessionClock

    path = tmp_path / "clock-offset"
    path.write_text("8000\n")
    monkeypatch.setattr("robot.go2_service.time.time", lambda: 100.0)
    clock = SessionClock(path, 0)
    assert clock() == 92.0
    path.write_text("9000\n")
    assert clock() == 91.0
    path.write_text("invalid\n")
    assert clock() == 100.0


def test_motion_receipt_rejects_invalid_measurements():
    receipt = {
        "completed": True, "stop_acknowledged": True, "final_state_available": True,
        "stationary": True, "pre_motion_stop_acknowledged": True, "state_marker": 100,
        "dx_m": .5, "dy_m": 0.0,
    }
    assert valid_motion_receipt(receipt)
    for name, value in [("dx_m", float("nan")), ("dx_m", 100001), ("state_marker", True), ("unexpected", 1), ("completed", False)]:
        candidate = dict(receipt)
        candidate[name] = value
        assert not valid_motion_receipt(candidate)
