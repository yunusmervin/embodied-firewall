"""Outbound HIL adapter for simulated ROS 2 control."""

import argparse
import asyncio
import ipaddress
import json
import logging
import signal
import time
from pathlib import Path

from gateway.crypto.transport import Transport, identify, watch_session
from protocols.efw import (
    MAX_FRAME, Frame, Link, ProtocolError, error_result, heartbeats,
    supervise, valid_id, valid_state,
)

LOG = logging.getLogger("adapter")
LINK_ERRORS = (ProtocolError, OSError, asyncio.TimeoutError)


class RosControl:
    def __init__(self, node):
        from geometry_msgs.msg import Twist
        from std_srvs.srv import Trigger

        self.node, self.twist, self.trigger = node, Twist, Trigger
        self.velocity = node.create_publisher(Twist, "/efw/sim/velocity", 1)
        self.clients = {action: node.create_client(Trigger, f"/efw/sim/{action}")
                        for action in ("stand", "crouch", "stop", "status")}

    async def spin(self):
        import rclpy

        while True:
            rclpy.spin_once(self.node, timeout_sec=0)
            await asyncio.sleep(.01)

    async def call(self, action):
        client = self.clients[action]
        if not client.service_is_ready():
            raise RuntimeError("ROS 2 simulation unavailable")
        future = client.call_async(self.trigger.Request())
        limit = time.monotonic() + .65
        try:
            while not future.done() and time.monotonic() < limit:
                await asyncio.sleep(.01)
            if not future.done():
                raise asyncio.TimeoutError("ROS 2 request timed out")
            response = future.result()
            if not response.success:
                raise RuntimeError("ROS 2 state unavailable")
            return response.message
        finally:
            if not future.done():
                client.remove_pending_request(future)

    async def state(self):
        snapshot = json.loads(await self.call("status"))
        if not valid_state(snapshot):
            raise RuntimeError("invalid ROS 2 state")
        return snapshot

    def stop(self):
        # Same publisher as the motion stream, preserving its DDS ordering.
        if self.node.context.ok():
            self.velocity.publish(self.twist())

    async def execute(self, payload):
        action = payload["action"]
        if action == "move":
            command = self.twist()
            command.linear.x = float(payload["x"])
            command.linear.y = float(payload["y"])
            command.angular.z = float(payload["yaw"])
            deadline = time.monotonic() + payload["duration_ms"] / 1000
            try:
                while (left := deadline - time.monotonic()) > 0:
                    self.velocity.publish(command)
                    await asyncio.sleep(min(.075, left))
            finally:
                self.stop()
        elif action in ("stand", "crouch", "stop"):
            if action == "stop":
                self.stop()
            await self.call(action)
        return await self.state()


class Adapter:
    def __init__(self, control, robot_id="go2-sim", gateway_id="rk3588", transport=None):
        self.control, self.robot_id, self.gateway_id = control, robot_id, gateway_id
        self.transport = transport

    async def report(self, link):
        while True:
            try:
                snapshot = await self.control.state()
            except (RuntimeError, asyncio.TimeoutError, ValueError):
                pass
            else:
                await link.write(Frame("state", self.robot_id, snapshot))
            await asyncio.sleep(.4)

    async def dispatch(self, link, frame):
        if self.transport and (frame.deadline_ms is None or frame.deadline_ms < time.time_ns() // 1_000_000):
            await link.write(error_result(frame, "expired"))
            return
        LOG.info("execute request_id=%s action=%s", frame.request_id, frame.payload["action"])
        try:
            state = await asyncio.wait_for(self.control.execute(frame.payload), 3.1)
            result = Frame("result", self.robot_id, {"ok": True, "state": state}, frame.request_id)
        except asyncio.TimeoutError:
            self.control.stop()
            result = error_result(frame, "timeout")
        except (RuntimeError, ValueError):
            self.control.stop()
            result = error_result(frame, "unavailable")
        await link.write(result)
        LOG.info("result request_id=%s ok=%s", frame.request_id, result.payload["ok"])

    async def read(self, link):
        active = None
        reader = asyncio.create_task(link.read())
        try:
            while True:
                tasks = (reader, active) if active is not None else (reader,)
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                if active in done:
                    active.result()
                    active = None
                if reader not in done:
                    continue
                frame = reader.result()
                reader = asyncio.create_task(link.read())
                if frame.kind == "heartbeat" and frame.device_id == self.gateway_id:
                    continue
                if frame.kind != "command" or frame.device_id != self.robot_id:
                    raise ProtocolError("unexpected gateway frame")
                if active is not None:
                    await link.write(error_result(frame, "busy"))
                else:
                    active = asyncio.create_task(self.dispatch(link, frame))
        finally:
            self.control.stop()
            tasks = [task for task in (active, reader) if task is not None]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def connect(self, host, port):
        while True:
            link = None
            try:
                options = self.transport.outgoing("gateway", self.gateway_id) if self.transport else {}
                stream = await asyncio.wait_for(asyncio.open_connection(host, port, limit=MAX_FRAME, **options), 5)
                link = Link(*stream)
                binding = await identify(self.transport, link, "robot", self.robot_id, "gateway", self.gateway_id, initiator=True)
                LOG.info("gateway connected device=%s", self.robot_id)
                await watch_session(self.transport, "gateway", self.gateway_id, binding,
                                    heartbeats(link, self.robot_id), self.read(link), self.report(link))
            except LINK_ERRORS as error:
                LOG.info("gateway session closed: %s", type(error).__name__)
            finally:
                if link is not None:
                    await link.close()
            await asyncio.sleep(.5)


async def run_adapter(control, adapter, args):
    loop = asyncio.get_running_loop()
    parent = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, parent.cancel)
    try:
        await supervise(control.spin(), adapter.connect(str(args.gateway_ip), args.gateway_port))
    except asyncio.CancelledError:
        pass
    finally:
        loop.remove_signal_handler(signal.SIGTERM)


def main():
    import rclpy
    from rclpy.signals import SignalHandlerOptions

    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--lab-plaintext", action="store_true")
    mode.add_argument("--tls-dir", type=Path)
    parser.add_argument("--gateway-ip", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--gateway-port", type=int, required=True)
    parser.add_argument("--robot-id", default="go2-sim")
    parser.add_argument("--gateway-id", default="rk3588")
    args = parser.parse_args()
    if not all(valid_id(v) for v in (args.robot_id, args.gateway_id)):
        parser.error("invalid device ID")
    logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
    rclpy.init(args=[], signal_handler_options=SignalHandlerOptions.NO)
    node = rclpy.create_node("efw_gateway_adapter")
    control = RosControl(node)
    transport = Transport(args.tls_dir, client=True) if args.tls_dir else None
    adapter = Adapter(control, args.robot_id, args.gateway_id, transport)
    try:
        asyncio.run(run_adapter(control, adapter, args))
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
