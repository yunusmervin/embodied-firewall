import asyncio
import unittest

import httpx

from cloud.backend.hil import Center, create_app
from gateway.transport.service import Gateway, GatewayConfig
from protocols.efw import Frame, Link, handshake

STATE = {
    "position_m": {"x": .2, "y": 0}, "velocity_mps": {"x": 0, "y": 0},
    "yaw_rate_radps": 0, "joint_positions_rad": {"FL_hip_joint": .07},
}


async def until(condition):
    for _ in range(100):
        if condition():
            return
        await asyncio.sleep(.02)
    raise AssertionError("expected state was not reached")


class CloudTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_api_through_gateway(self):
        center = Center("127.0.0.1")
        gateway = Gateway(GatewayConfig("127.0.0.1", "go2-sim"))
        app = create_app(center, "127.0.0.1", 0)
        async with app.router.lifespan_context(app):
            server = await asyncio.start_server(gateway.robot_connected, "127.0.0.1", 0)
            connector = asyncio.create_task(gateway.connect_cloud("127.0.0.1", app.state.gateway_port))
            async with server, httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://loopback") as client:
                robot = None
                try:
                    command_url = "/devices/go2-sim/commands"
                    offline = await client.post(command_url, json={"action": "status"})
                    self.assertEqual(offline.json()["error"], "offline")
                    bad = await client.post(command_url, json={"action": "move", "x": 5})
                    self.assertEqual(bad.status_code, 422)

                    await until(lambda: gateway.cloud is not None)
                    robot = Link(*await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1]))
                    await handshake(robot, "robot", "go2-sim", "gateway", "rk3588", initiator=True)
                    await until(lambda: center.online)
                    await robot.write(Frame("state", "go2-sim", STATE))
                    await until(lambda: center.snapshot == STATE)

                    response = asyncio.create_task(client.post(command_url, json={"action": "status"}))
                    frame = await robot.read()
                    invalid_id = "0" * 32 if frame.request_id != "0" * 32 else "1" * 32
                    await robot.write(Frame("result", "go2-sim", {"ok": True, "state": STATE}, invalid_id))
                    self.assertFalse(response.done())
                    busy = await client.post(command_url, json={"action": "status"})
                    self.assertEqual(busy.json()["error"], "busy")
                    await robot.write(Frame("result", "go2-sim", {"ok": True, "state": STATE}, frame.request_id))
                    self.assertEqual((await response).json()["request_id"], frame.request_id)

                    response = asyncio.create_task(client.post(command_url, json={"action": "stop"}))
                    await robot.read()
                    await robot.close()
                    self.assertEqual((await response).json()["error"], "disconnected")
                    await until(lambda: not center.online)
                    self.assertIsNone((await client.get("/devices/go2-sim")).json()["state"])
                finally:
                    if robot:
                        await robot.close()
                    connector.cancel()
                    await asyncio.gather(connector, return_exceptions=True)
