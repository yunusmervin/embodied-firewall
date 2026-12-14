"""Single-device RK3588 gateway for the authenticated-peer design's P2 lab link."""

import argparse
import asyncio
import ipaddress
import logging
import platform
import socket
import struct
import sqlite3
import time
from pathlib import Path
from dataclasses import dataclass
from uuid import uuid4

from gateway.audit.events import event
from gateway.crypto.transport import Transport, identify, watch_session
from gateway.policy.rules import Policies
from protocols.go2_onboard import fixed_params, FORBIDDEN_ACTIONS, MOTION_ACTIONS, MOTION_CHECKS, MOTION_FAILURES, MOTION_TIMEOUT, valid_motion_receipt
from protocols.efw import (
    COMMAND_TIMEOUT, MAX_FRAME, Frame, Link, ProtocolError, error_result,
    heartbeats, supervise, valid_id, valid_state,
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
    def __init__(self, config, transport=None, policies=None, onboard=None, onboard_posture=False, onboard_motion=False):
        self.config, self.transport, self.policies = config, transport, policies
        self.robot = None
        self.onboard = onboard
        self.onboard_posture = onboard_posture
        self.onboard_motion = onboard_motion
        self.onboard_online = False
        self.onboard_status = "jetson_unreachable"
        self.onboard_motion_active = False
        self.onboard_gate = asyncio.Lock()
        self.onboard_snapshot = None
        self.onboard_sampled_at = 0.0
        self.cloud = None
        self.pending = None

    def presence(self):
        if self.onboard:
            return Frame("presence", self.config.robot_id, {
                "online": self.onboard_online, "onboard_status": self.onboard_status,
            })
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

    def validate_request(self, frame, role="cloud", subject=None):
        subject = self.config.cloud_id if subject is None else subject
        now = time.time_ns() // 1_000_000
        if frame.deadline_ms is None or not now <= frame.deadline_ms <= now + 6000:
            return "expired"
        allowed, version = self.policies.authorize(role, subject, frame)
        event("policy_decision", request_id=frame.request_id, target=frame.device_id,
              subject=subject, action=frame.payload["action"], allowed=allowed, version=version)
        if not allowed:
            return "denied"
        try:
            fresh = self.transport.registry.claim(
                role, subject, frame.request_id, max(frame.deadline_ms, now + 60_000), now,
            )
        except sqlite3.Error:
            return "unavailable"
        return None if fresh else "duplicate"

    async def read_onboard_pose(self, request_id, subject, deadline):
        from robot.go2_transport import query

        request = dict(request_id=request_id, target=self.config.robot_id, subject=subject,
                       action="get_pose", params={}, expires_ms=deadline)
        raw = await query(*self.onboard, request)
        state = {
            "source": "go2-odometry",
            "position_m": {"x": raw["x_m"], "y": raw["y_m"]},
            "velocity_mps": {"x": raw["vx_mps"], "y": raw["vy_mps"]},
            "yaw_rate_radps": raw["yaw_rate_radps"],
        }
        if self.onboard_motion:
            diagnostics = await query(*self.onboard, dict(
                request, action="status", request_id=uuid4().hex,
            ))
            state["motion"] = {name: diagnostics[name] for name in
                               ("standing", "stationary", "stop_latched", "ready_for_walk", "marker", "body_height_m")}
        if not valid_state(state):
            raise ProtocolError("invalid Jetson odometry")
        return state

    async def monitor_onboard(self):
        from robot.go2_transport import RemoteUnavailable

        while True:
            async with self.onboard_gate:
                sampled = not self.onboard_motion_active
                status = "online"
                if sampled:
                    try:
                        state = await asyncio.wait_for(self.read_onboard_pose(
                            uuid4().hex, self.config.gateway_id, time.time_ns() // 1_000_000 + 3500,
                        ), COMMAND_TIMEOUT)
                    except RemoteUnavailable as error:
                        state = None
                        status = error.code
                    except (ValueError, KeyError, OSError, asyncio.TimeoutError):
                        state = None
                        status = "jetson_unreachable"
                    except Exception as error:
                        state = None
                        status = "jetson_unreachable"
                        event("onboard_monitor_error", reason=type(error).__name__)
            if not sampled:
                await asyncio.sleep(.1)
                continue
            if state is not None:
                self.onboard_snapshot = state
                self.onboard_sampled_at = time.monotonic()
            else:
                self.onboard_snapshot = None
            self.onboard_online = state is not None
            if self.onboard_status != status:
                self.onboard_status = status
                await self.announce()
            if self.onboard_online and self.cloud is not None:
                try:
                    await self.cloud.write(Frame("state", self.config.robot_id, state))
                except LINK_ERRORS:
                    pass
            await asyncio.sleep(1)

    async def forward_onboard(self, cloud, frame, role="cloud", subject=None):
        subject = self.config.cloud_id if subject is None else subject
        error = self.validate_request(frame, role, subject)
        action = frame.payload["action"]
        motion_action = self.onboard_motion and action in ("stop", "resume_motion", *FORBIDDEN_ACTIONS, *MOTION_ACTIONS)
        if (not error and action not in ("status", *MOTION_CHECKS) and not motion_action
                and not (self.onboard_posture and action in ("stand", "crouch"))):
            error = "denied"
        if not error and not self.onboard_online and action != "stop":
            error = "offline"
        if not error:
            from robot.go2_transport import RemoteUnavailable, query

            try:
                if action == "status":
                    if role == "cloud" and self.onboard_snapshot is not None and time.monotonic() - self.onboard_sampled_at < 2:
                        state = self.onboard_snapshot
                    else:
                        state = await asyncio.wait_for(self.read_onboard_pose(
                            frame.request_id, subject, frame.deadline_ms,
                        ), COMMAND_TIMEOUT)
                else:
                    request = dict(request_id=frame.request_id, subject=subject,
                                   target=self.config.robot_id, action=action, params=fixed_params(action),
                                   expires_ms=frame.deadline_ms)
                    timeout = MOTION_TIMEOUT + 17 if action in MOTION_ACTIONS else COMMAND_TIMEOUT + (2 if action == "stop" else 0)
                    if action in MOTION_ACTIONS:
                        async with self.onboard_gate:
                            self.onboard_motion_active = True
                            try:
                                receipt = await asyncio.wait_for(query(*self.onboard, request), timeout)
                            finally:
                                self.onboard_motion_active = False
                    else:
                        receipt = await asyncio.wait_for(query(*self.onboard, request), timeout)
                    if action in MOTION_ACTIONS:
                        if not valid_motion_receipt(receipt):
                            raise ProtocolError("invalid Jetson receipt")
                    else:
                        if action == "resume_motion":
                            expected = {"resumed"}
                        elif action == "stop":
                            expected = {"stop_requested", "stop_acknowledged"}
                        else:
                            expected = {"verified" if action in MOTION_CHECKS else "accepted"}
                        if set(receipt) != expected or not all(value is True for value in receipt.values()):
                            raise ProtocolError("invalid Jetson receipt")
                    state = None
            except RemoteUnavailable as failure:
                error = failure.code if failure.code in MOTION_FAILURES else "unavailable"
            except (ValueError, KeyError, OSError, asyncio.TimeoutError):
                error = "unavailable"
        if error:
            result = error_result(frame, error)
        else:
            payload = {"ok": True, "state": state} if state is not None else {"ok": True, **receipt}
            result = Frame("result", self.config.robot_id, payload, frame.request_id)
        await cloud.write(result)
        diagnostics = receipt if not error and action in MOTION_ACTIONS else {}
        event("command_result", request_id=frame.request_id, ok=not error, reason=error, **diagnostics)

    async def local_apps(self, uid):
        active = asyncio.Lock()

        async def handle(reader, writer):
            link = Link(reader, writer)
            try:
                credentials = writer.get_extra_info("socket").getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
                if struct.unpack("3i", credentials)[1] != uid:
                    return
                frame = await link.read()
                if frame.kind != "command" or frame.device_id != self.config.robot_id:
                    return
                if active.locked():
                    await link.write(error_result(frame, "busy"))
                    return
                async with active:
                    await self.forward_onboard(link, frame, "local", "uid-" + str(uid))
            except (ValueError, OSError, asyncio.TimeoutError):
                pass
            finally:
                await link.close()

        server = await asyncio.start_unix_server(handle, path="\0efw.go2." + str(uid), limit=MAX_FRAME)
        async with server:
            await server.serve_forever()

    async def forward(self, cloud, frame):
        if self.onboard is not None:
            await self.forward_onboard(cloud, frame)
            return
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
            if self.onboard and action == "device":
                await cloud.write(error_result(frame, "denied"))
                return
            if action == "policy":
                self.policies.install(frame.payload["policy"])
            elif action == "device":
                requested = {key: frame.payload[key] for key in ("fingerprint", "enabled")}
                previous = registry.identity("robot", device_id)
                if previous != requested:
                    registry.configure("robot", device_id, **requested)
                    if self.robot is not None:
                        await self.robot.close()
            view = {"enabled": True, "fingerprint": None} if self.onboard else registry.identity("robot", device_id)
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
        stop_task = None
        reader = asyncio.create_task(cloud.read())
        try:
            while True:
                tasks = tuple(task for task in (reader, active, stop_task) if task is not None)
                done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
                if active in done:
                    active.result()
                    active = None
                if stop_task in done:
                    stop_task.result()
                    stop_task = None
                if reader not in done:
                    continue
                frame = reader.result()
                reader = asyncio.create_task(cloud.read())
                if frame.kind == "heartbeat" and frame.device_id == self.config.cloud_id:
                    continue
                if frame.kind not in ("command", "management") or frame.device_id != self.config.robot_id:
                    raise ProtocolError("unexpected cloud frame")
                if self.onboard_motion and frame.kind == "command" and frame.payload["action"] == "stop":
                    if stop_task is not None:
                        await cloud.write(error_result(frame, "busy"))
                    else:
                        stop_task = asyncio.create_task(self.forward(cloud, frame))
                elif active is not None:
                    await cloud.write(error_result(frame, "busy"))
                else:
                    handler = self.manage if frame.kind == "management" else self.forward
                    active = asyncio.create_task(handler(cloud, frame))
        finally:
            tasks = [task for task in (active, stop_task, reader) if task is not None]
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
    onboard = None
    if args.onboard_key:
        from protocols.go2_onboard import NodeKeys
        key = NodeKeys(args.onboard_key, args.jetson_signers)
        onboard = (str(args.robot_ip), args.onboard_port, str(args.listen_ip), key)
    gateway = Gateway(GatewayConfig(str(args.robot_ip), args.robot_id, args.gateway_id), transport, policy, onboard, args.onboard_posture, args.onboard_motion)
    if onboard:
        services = [gateway.connect_cloud(str(args.cloud_ip), args.cloud_port), gateway.monitor_onboard()]
        if args.local_app_uid is not None:
            services.append(gateway.local_apps(args.local_app_uid))
        await supervise(*services)
        return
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
    parser.add_argument("--local-app-uid", type=int)
    parser.add_argument("--jetson-signers", type=Path)
    parser.add_argument("--onboard-key", type=Path)
    parser.add_argument("--onboard-port", type=int, default=48440)
    parser.add_argument("--onboard-posture", action="store_true")
    parser.add_argument("--onboard-motion", action="store_true")
    args = parser.parse_args()
    if args.onboard_motion and not args.onboard_posture:
        parser.error("--onboard-motion requires --onboard-posture")
    if args.local_app_uid is not None and (not args.onboard_key or args.local_app_uid <= 0):
        parser.error("local app requires onboard mode and a non-root UID")
    if bool(args.onboard_key) != bool(args.jetson_signers):
        parser.error("onboard signing key and Jetson signers must be configured together")
    if args.onboard_posture and not args.onboard_key:
        parser.error("--onboard-posture requires --onboard-key")
    if args.onboard_key and (not args.tls_dir or args.robot_id != "go2-real"):
        parser.error("onboard mode requires TLS and --robot-id go2-real")
    if args.tls_dir and not args.policy:
        parser.error("secure mode requires --policy")
    if args.listen_ip.is_unspecified or not all(valid_id(v) for v in (args.robot_id, args.gateway_id)):
        parser.error("explicit listen address and valid device IDs required")
    logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
    asyncio.run(serve(args))


if __name__ == "__main__":
    main()
