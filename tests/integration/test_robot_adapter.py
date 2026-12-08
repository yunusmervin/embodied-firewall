import asyncio
import unittest
from types import SimpleNamespace

from protocols.efw import Frame, Link, handshake
from simulation.robot_adapter.service import Adapter, RosControl

STATE = {
    "position_m": {"x": 0, "y": 0}, "velocity_mps": {"x": 0, "y": 0},
    "yaw_rate_radps": 0, "joint_positions_rad": {"FL_hip_joint": .07},
}


class Control:
    def __init__(self):
        self.started = asyncio.Event()
        self.stopped = asyncio.Event()

    async def state(self):
        return STATE

    async def execute(self, payload):
        if payload["action"] == "move":
            self.started.set()
            await asyncio.Event().wait()
        return STATE

    def stop(self):
        self.stopped.set()


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_status_result_and_disconnect_stop(self):
        control = Control()
        adapter = Adapter(control)
        finished = asyncio.Event()

        async def gateway(reader, writer):
            link = Link(reader, writer)
            try:
                await handshake(link, "gateway", "rk3588", "robot", "go2-sim", initiator=False)
                await link.write(Frame("command", "go2-sim", {"action": "status"}, "1" * 32))
                while True:
                    result = await link.read()
                    if result.kind == "result":
                        break
                self.assertEqual(result.request_id, "1" * 32)
                self.assertEqual(result.payload, {"ok": True, "state": STATE})
                await link.write(Frame("command", "go2-sim",
                                       {"action": "move", "x": .2, "y": 0, "yaw": 0, "duration_ms": 500}, "2" * 32))
                await asyncio.wait_for(control.started.wait(), 1)
                finished.set()
            finally:
                await link.close()

        server = await asyncio.start_server(gateway, "127.0.0.1", 0)
        async with server:
            task = asyncio.create_task(adapter.connect("127.0.0.1", server.sockets[0].getsockname()[1]))
            try:
                await asyncio.wait_for(finished.wait(), 3)
                await asyncio.wait_for(control.stopped.wait(), 1)
            finally:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    async def test_command_timeout_returns_error_and_stops(self):
        class TimedOutControl(Control):
            async def execute(self, payload):
                raise asyncio.TimeoutError()

        control = TimedOutControl()
        result = []

        async def write(frame):
            result.append(frame)

        command = Frame("command", "go2-sim", {"action": "stand"}, "a" * 32)
        await Adapter(control).dispatch(SimpleNamespace(write=write), command)
        self.assertTrue(control.stopped.is_set())
        self.assertEqual(result, [Frame("result", "go2-sim", {"ok": False, "error": "timeout"}, command.request_id)])

    async def test_ros_move_always_ends_with_zero(self):
        def twist():
            return SimpleNamespace(linear=SimpleNamespace(x=0., y=0.), angular=SimpleNamespace(z=0.))

        class TestRos(RosControl):
            def __init__(self):
                self.node = SimpleNamespace(context=SimpleNamespace(ok=lambda: True))
                self.twist = twist
                self.published = []
                self.velocity = SimpleNamespace(publish=self.publish)

            def publish(self, message):
                for value in (message.linear.x, message.linear.y, message.angular.z):
                    if type(value) is not float:
                        raise AssertionError("ROS 2 Twist fields must be floating point")
                self.published.append(message.linear.x)

            async def state(self):
                return STATE

        control = TestRos()
        await control.execute({"action": "move", "x": .2, "y": 0, "yaw": 0, "duration_ms": 50})
        self.assertEqual(control.published, [.2, 0])
        command = asyncio.create_task(control.execute({"action": "move", "x": .2, "y": 0, "yaw": 0, "duration_ms": 2000}))
        await asyncio.sleep(.01)
        command.cancel()
        await asyncio.gather(command, return_exceptions=True)
        self.assertEqual(control.published[-2:], [.2, 0])
