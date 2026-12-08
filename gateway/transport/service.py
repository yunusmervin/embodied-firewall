"""Single-device RK3588 gateway for the authenticated-peer design's P2 lab link."""

import argparse
import asyncio
import ipaddress
import logging
import platform
import sqlite3
import time
from pathlib import Path
from dataclasses import dataclass

from gateway.audit.events import event
from gateway.crypto.transport import Transport, identify, watch_session
from gateway.policy.rules import Policies
from protocols.efw import (
    COMMAND_TIMEOUT, MAX_FRAME, Frame, Link, ProtocolError, error_result,
    heartbeats, supervise, valid_id,
)

LOG = logging.getLogger("gateway")
LINK_ERRORS = (ProtocolError, OSError, asyncio.TimeoutError)


@dataclass(frozen=True)
class GatewayConfig:
    robot_ip: str
    robot_id: str
    gateway_id: str = "rk3588"
    cloud_id: str = "cloud"


class Gateway:
    def __init__(self, config, transport=None, policies=None):
        self.config, self.transport, self.policies = config, transport, policies
        self.robot = None
        self.cloud = None
        self.pending = None

    def presence(self):
        online = self.robot is not None
        tls = self.robot.writer.get_extra_info("ssl_object") if online else None
        return Frame("presence", self.config.robot_id, {"online": online, "tls": tls.version() if tls else None})

    async def robot_connected(self, reader, writer):
        link = Link(reader, writer)
        try:
            address = writer.get_extra_info("peername")
            if address is None or address[0] != self.config.robot_ip or self.cloud is None or self.robot is not None:
                return
            binding = await identify(self.transport, link, "gateway", self.config.gateway_id, "robot", self.config.robot_id, initiator=False)
            if self.cloud is None or self.robot is not None:
                return
            self.robot = link
            LOG.info("robot online device=%s", self.config.robot_id)
            await self.announce()
            await watch_session(self.transport, "robot", self.config.robot_id, binding,
                                heartbeats(link, self.config.gateway_id), self.read_robot(link))
        except LINK_ERRORS as error:
            event("connection_closed", role="robot", reason=type(error).__name__)
            LOG.info("robot session closed: %s", type(error).__name__)
        finally:
            if self.robot is link:
                self.robot = None
                if self.pending is not None and not self.pending[1].done():
                    self.pending[1].set_result(None)
                await self.announce()
            await link.close()

    async def announce(self):
        if self.cloud is not None:
            try:
                await self.cloud.write(self.presence())
            except LINK_ERRORS:
                await self.cloud.close()

    async def read_robot(self, robot):
        while True:
            frame = await robot.read()
            if frame.device_id != self.config.robot_id:
                raise ProtocolError("unexpected robot ID")
            if frame.kind == "heartbeat":
                continue
            if frame.kind == "state":
                if self.cloud is not None:
                    await self.cloud.write(frame)
                continue
            if frame.kind != "result":
                raise ProtocolError("unexpected robot frame")
            if self.pending is not None:
                request, future = self.pending
                if frame.request_id == request and not future.done():
                    future.set_result(frame)

    def validate_request(self, frame):
        now = time.time_ns() // 1_000_000
        if frame.deadline_ms is None or not now <= frame.deadline_ms <= now + 6000:
            return "expired"
        allowed, version = self.policies.authorize("cloud", self.config.cloud_id, frame)
        event("policy_decision", request_id=frame.request_id, target=frame.device_id,
              action=frame.payload["action"], allowed=allowed, version=version)
        if not allowed:
            return "denied"
        try:
            fresh = self.transport.registry.claim(
                "cloud", self.config.cloud_id, frame.request_id, max(frame.deadline_ms, now + 60_000), now,
            )
        except sqlite3.Error:
            return "unavailable"
        return None if fresh else "duplicate"

    async def forward(self, cloud, frame):
        robot = self.robot
        if robot is None:
            await cloud.write(error_result(frame, "offline"))
            return
        if self.pending is not None:
            await cloud.write(error_result(frame, "busy"))
            return

        if self.transport is not None:
            error = self.validate_request(frame)
            if error:
                event("command_rejected", request_id=frame.request_id, reason=error)
                await cloud.write(error_result(frame, error))
                return

        future = asyncio.get_running_loop().create_future()
        self.pending = frame.request_id, future
        result = error_result(frame, "disconnected")
        try:
            LOG.info("forward request_id=%s action=%s", frame.request_id, frame.payload["action"])
            await robot.write(frame)
            result = await asyncio.wait_for(future, COMMAND_TIMEOUT)
            if result is None:
                result = error_result(frame, "disconnected")
        except asyncio.TimeoutError:
            await robot.close()
            result = error_result(frame, "timeout")
        except OSError:
            result = error_result(frame, "disconnected")
        finally:
            self.pending = None
        await cloud.write(result)
        event("command_result", request_id=frame.request_id, ok=result.payload["ok"],
              reason=result.payload.get("error"))
        LOG.info("result request_id=%s ok=%s", frame.request_id, result.payload["ok"])

    async def manage(self, cloud, frame):
        if self.transport is None:
            await cloud.write(error_result(frame, "denied"))
            return
        registry = self.transport.registry
        device_id = self.config.robot_id
        action = frame.payload["action"]
        try:
            if action == "policy":
                self.policies.install(frame.payload["policy"])
            elif action == "device":
                requested = {key: frame.payload[key] for key in ("fingerprint", "enabled")}
                previous = registry.identity("robot", device_id)
                if previous != requested:
                    registry.configure("robot", device_id, **requested)
                    if self.robot is not None:
                        await self.robot.close()
            view = registry.identity("robot", device_id)
            if view is None:
                raise ValueError("configured robot is not registered")
            view["policy_version"] = self.policies.refresh()
        except (ValueError, OSError, sqlite3.Error):
            event("management_rejected", action=action, request_id=frame.request_id)
            await cloud.write(error_result(frame, "invalid"))
            return
        if action != "describe":
            event("management_applied", action=action, request_id=frame.request_id, target=device_id,
                  version=view["policy_version"])
        await cloud.write(Frame("management_result", device_id, {"ok": True, "management": view}, frame.request_id))

    async def read_cloud(self, cloud):
        active = None
        reader = asyncio.create_task(cloud.read())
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
                reader = asyncio.create_task(cloud.read())
                if frame.kind == "heartbeat" and frame.device_id == self.config.cloud_id:
                    continue
                if frame.kind not in ("command", "management") or frame.device_id != self.config.robot_id:
                    raise ProtocolError("unexpected cloud frame")
                if active is not None:
                    await cloud.write(error_result(frame, "busy"))
                else:
                    handler = self.manage if frame.kind == "management" else self.forward
                    active = asyncio.create_task(handler(cloud, frame))
        finally:
            tasks = [task for task in (active, reader) if task is not None]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def connect_cloud(self, host, port):
        while True:
            link = None
            try:
                options = self.transport.outgoing("cloud", self.config.cloud_id) if self.transport else {}
                stream = await asyncio.wait_for(asyncio.open_connection(host, port, limit=MAX_FRAME, **options), 5)
                link = Link(*stream)
                binding = await identify(self.transport, link, "gateway", self.config.gateway_id, "cloud", self.config.cloud_id, initiator=True)
                self.cloud = link
                LOG.info("cloud connected")
                await link.write(self.presence())
                await watch_session(self.transport, "cloud", self.config.cloud_id, binding,
                                    heartbeats(link, self.config.gateway_id), self.read_cloud(link))
            except LINK_ERRORS as error:
                event("connection_closed", role="cloud", reason=type(error).__name__)
                LOG.info("cloud session closed: %s", type(error).__name__)
            finally:
                self.cloud = None
                if self.robot is not None:
                    await self.robot.close()
                if link is not None:
                    await link.close()
            await asyncio.sleep(.5)


async def serve(args):
    transport = Transport(args.tls_dir, server=True, client=True) if args.tls_dir else None
    if transport:
        transport.registry.initialize()
    policy = Policies(args.policy, transport.registry) if transport else None
    gateway = Gateway(GatewayConfig(str(args.robot_ip), args.robot_id, args.gateway_id), transport, policy)
    options = transport.incoming() if transport else {}
    listener = await asyncio.start_server(gateway.robot_connected, str(args.listen_ip), args.listen_port, limit=MAX_FRAME, **options)
    async with listener:
        LOG.info("gateway listening on %s arch=%s", listener.sockets[0].getsockname(), platform.machine())
        await supervise(listener.serve_forever(), gateway.connect_cloud(str(args.cloud_ip), args.cloud_port))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--lab-plaintext", action="store_true")
    mode.add_argument("--tls-dir", type=Path)
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--listen-ip", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--listen-port", type=int, default=0)
    parser.add_argument("--robot-ip", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--robot-id", default="go2-sim")
    parser.add_argument("--gateway-id", default="rk3588")
    parser.add_argument("--cloud-ip", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--cloud-port", type=int, required=True)
    args = parser.parse_args()
    if args.tls_dir and not args.policy:
        parser.error("secure mode requires --policy")
    if args.listen_ip.is_unspecified or not all(valid_id(v) for v in (args.robot_id, args.gateway_id)):
        parser.error("explicit listen address and valid device IDs required")
    logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
    asyncio.run(serve(args))


if __name__ == "__main__":
    main()
