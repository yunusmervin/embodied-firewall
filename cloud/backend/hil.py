"""Loopback FastAPI command API and inbound HIL gateway session."""

import argparse
import asyncio
import hmac
import ipaddress
import math
import os
import json
import logging
import uuid
import time
from pathlib import Path
from contextlib import asynccontextmanager, nullcontext

from cloud.backend.demo_reports import configure_reports, reporter_token
from cloud.backend.session_metrics import SessionMetrics
from gateway.audit.events import event
from gateway.crypto.transport import Transport, identify, watch_session

import uvicorn
from fastapi import FastAPI, HTTPException, Request

from protocols.go2_onboard import FORBIDDEN_ACTIONS, MOTION_ACTIONS, MOTION_CHECKS, MOTION_TIMEOUT
from protocols.efw import (
    MAX_FRAME, Frame, Link, ProtocolError, error_result, heartbeats,
    unique_fields, valid_command, valid_id,
)

LOG = logging.getLogger("cloud")
LINK_ERRORS = (ProtocolError, OSError, asyncio.TimeoutError)
API_MAX_BODY = 1024


class Center:
    def __init__(self, gateway_ip, gateway_id="rk3588", robot_id="go2-sim", transport=None):
        self.gateway_ip, self.gateway_id, self.robot_id = gateway_ip, gateway_id, robot_id
        self.transport = transport
        self.link = None
        self.online = False
        self.snapshot = None
        self.robot_tls = None
        self.onboard_status = None
        self.management_view = None
        self.last_state_at = None
        self.record = lambda *_args, **_fields: None
        self.pending = {}
        self.handlers = set()
        self.metrics = SessionMetrics()
        self.fence_monitor = None

    async def connected(self, reader, writer):
        link = Link(reader, writer)
        handler = asyncio.current_task()
        self.handlers.add(handler)
        try:
            address = writer.get_extra_info("peername")
            if address is None or address[0] != self.gateway_ip or self.link is not None:
                return
            binding = await identify(self.transport, link, "cloud", "cloud", "gateway", self.gateway_id, initiator=False)
            if self.link is not None:
                return
            self.metrics = SessionMetrics()
            self.link = link
            LOG.info("gateway connected id=%s", self.gateway_id)
            self.record("gateway_connected", device_id=self.gateway_id, tls=self.gateway_tls())
            await watch_session(self.transport, "gateway", self.gateway_id, binding, heartbeats(link, "cloud"), self.receive(link))
        except LINK_ERRORS as error:
            event("connection_closed", role="gateway", reason=type(error).__name__)
            LOG.info("gateway session closed: %s", type(error).__name__)
        finally:
            if self.link is link:
                self.link = None
                self.online = False
                self.snapshot = None
                self.robot_tls = None
                self.onboard_status = None
                self.management_view = None
                self.last_state_at = None
                if self.fence_monitor:
                    self.fence_monitor.clear()
                self.record("gateway_disconnected", device_id=self.gateway_id)
                for frame, future in self.pending.values():
                    if not future.done():
                        future.set_result(error_result(frame, "disconnected"))
            self.handlers.discard(handler)
            await link.close()

    async def receive(self, link):
        while True:
            frame = await link.read()
            if frame.kind == "heartbeat" and frame.device_id == self.gateway_id:
                continue
            if frame.device_id != self.robot_id:
                raise ProtocolError("unexpected device")
            if frame.kind == "presence":
                changed = self.online != frame.payload["online"]
                self.online = frame.payload["online"]
                self.robot_tls = frame.payload.get("tls")
                self.onboard_status = frame.payload.get("onboard_status")
                if changed:
                    self.record("device_online" if self.online else "device_offline",
                                device_id=self.robot_id, tls=self.robot_tls)
                if not self.online:
                    if self.fence_monitor:
                        self.fence_monitor.clear()
                    self.snapshot = None
                    self.last_state_at = None
            elif frame.kind == "state" and self.online:
                self.snapshot = frame.payload
                self.last_state_at = time.time()
                self.metrics.observe("state")
                if self.fence_monitor:
                    self.fence_monitor.observe(self.snapshot.get("position_m"), self.last_state_at)
            elif frame.kind in ("result", "management_result"):
                pending = self.pending.get(frame.request_id)
                if pending is not None and not pending[1].done():
                    expected = "management_result" if pending[0].kind == "management" else "result"
                    if frame.kind != expected:
                        raise ProtocolError("unexpected result type")
                    self.metrics.observe(frame.kind)
                    pending[1].set_result(frame)
            else:
                raise ProtocolError("unexpected gateway message")

    def gateway_tls(self):
        session = self.link.writer.get_extra_info("ssl_object") if self.link else None
        return session.version() if session else None

    async def issue(self, payload):
        deadline = time.time_ns() // 1_000_000 + 4000 if self.transport else None
        request = Frame("command", self.robot_id, payload, uuid.uuid4().hex, deadline)
        result = await self.exchange(request)
        parameters = ({"speed_mps": round(math.hypot(payload["x"], payload["y"]), 3),
                       "yaw_radps": payload["yaw"], "duration_ms": payload["duration_ms"]}
                      if payload["action"] == "move" else {})
        self.record("command_result", device_id=request.device_id, request_id=request.request_id,
                    action=payload["action"], ok=result.payload["ok"], reason=result.payload.get("error"),
                    **parameters)
        return result

    async def manage(self, payload):
        request = Frame("management", self.robot_id, payload, uuid.uuid4().hex)
        result = await self.exchange(request)
        if result.payload["ok"]:
            self.management_view = result.payload["management"]
        if payload["action"] != "describe":
            self.record("gateway_management", device_id=request.device_id, request_id=request.request_id,
                        action=payload["action"], ok=result.payload["ok"], reason=result.payload.get("error"))
        return result

    async def exchange(self, request):
        link = self.link
        stopping = self.robot_id == "go2-real" and request.kind == "command" and request.payload["action"] == "stop"
        negative_test = request.kind == "command" and request.payload["action"] in FORBIDDEN_ACTIONS
        if link is None or (request.kind == "command" and not self.online and not stopping and not negative_test):
            return error_result(request, "offline")
        if request.kind == "management" and self.transport is None:
            return error_result(request, "denied")
        if self.pending and (not stopping or any(
                frame.payload["action"] == "stop" for frame, _ in self.pending.values())):
            return error_result(request, "busy")
        future = asyncio.get_running_loop().create_future()
        self.pending[request.request_id] = request, future
        try:
            LOG.info("sent request_id=%s action=%s", request.request_id, request.payload["action"])
            started = time.monotonic()
            metrics = self.metrics
            await link.write(request)
            metrics.observe(request.kind)
            timeout = MOTION_TIMEOUT + 11 if request.payload["action"] in MOTION_ACTIONS else 7 if stopping else 5
            result = await asyncio.wait_for(future, timeout)
            if request.kind == "command" and result.payload.get("error") != "disconnected":
                metrics.last_reply_ms = round((time.monotonic() - started) * 1000, 1)
            LOG.info("received request_id=%s ok=%s", request.request_id, result.payload["ok"])
            return result
        except asyncio.TimeoutError:
            await link.close()
            return error_result(request, "timeout")
        except OSError:
            await link.close()
            return error_result(request, "disconnected")
        finally:
            self.pending.pop(request.request_id, None)


def create_app(center, bind, port, api_token=None, *, management=None, admin_token=None, demo_rotation=None, rviz_frame=None, go2_camera_frame=None, go2_posture=False, go2_motion=False):
    demo = None

    @asynccontextmanager
    async def lifespan(app):
        options = center.transport.incoming() if center.transport else {}
        server = await asyncio.start_server(center.connected, bind, port, limit=MAX_FRAME, **options)
        app.state.gateway_port = server.sockets[0].getsockname()[1]
        try:
            async with server:
                if demo:
                    demo.nodes.start()
                with app.state.report_lifetime():
                    yield
        finally:
            if demo:
                await asyncio.to_thread(demo.close)
            handlers = list(center.handlers)
            for handler in handlers:
                handler.cancel()
            await asyncio.gather(*handlers, return_exceptions=True)

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    app.state.report_lifetime = nullcontext

    def check_operator(request, *, admin=False):
        if api_token is None and management is None:
            return
        authorization = request.headers.get("authorization", "").encode("utf-8")
        if admin_token is not None and hmac.compare_digest(authorization, b"Bearer " + admin_token):
            return True
        if api_token is not None and hmac.compare_digest(authorization, b"Bearer " + api_token):
            if admin:
                raise HTTPException(403, "administrator permission required")
            return False
        event("operator_rejected")
        center.record("operator_rejected")
        raise HTTPException(401, "operator authentication required")

    if management is not None:
        from cloud.backend.management import attach
        center.record = management.record
        attach(app, center, management, check_operator, demo_rotation=demo_rotation,
               rviz_frame=rviz_frame, go2_camera_frame=go2_camera_frame,
               go2_posture=go2_posture, go2_motion=go2_motion,
               security_lab=center.robot_id == "go2-sim" and rviz_frame is not None)

        proxy = center.robot_id == "go2-real" and os.getenv("EFW_DEMO_PROXY") == "1"
        reports = center.robot_id == "go2-real" and os.getenv("EFW_REPORT_BIND")
        if proxy or reports:
            reporter = reporter_token(admin_token, api_token)
        if proxy:
            from cloud.backend.demo_service import attach_demo, configured_demo
            demo = configured_demo()
            attach_demo(app, demo, check_operator, reporter)

            def record(kind, **fields):
                management.record(kind, **fields)
                if kind == "command_result":
                    try:
                        demo.behavior(fields)
                    except Exception:
                        LOG.warning("OTA dashboard behavior event not recorded")

            center.record = record

        if reports:
            app.state.report_lifetime = configure_reports(app, demo, check_operator, reporter)

    @app.get("/devices/{device_id}")
    async def device(device_id: str, request: Request):
        check_operator(request)
        if device_id != center.robot_id:
            raise HTTPException(404, "device not found")
        return {"device_id": device_id, "online": center.online, "state": center.snapshot}

    @app.post("/devices/{device_id}/commands")
    async def command(device_id: str, request: Request):
        check_operator(request)
        if device_id != center.robot_id:
            raise HTTPException(404, "device not found")
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > API_MAX_BODY:
                raise HTTPException(413, "command too large")
            data.extend(chunk)
        try:
            payload = json.loads(data.decode("utf-8"), object_pairs_hook=unique_fields)
        except (ValueError, RecursionError) as error:
            raise HTTPException(422, "invalid JSON command") from error
        if not valid_command(payload):
            raise HTTPException(422, "invalid command")
        if payload["action"] in FORBIDDEN_ACTIONS or payload["action"] in MOTION_ACTIONS or (device_id == "go2-real" and payload["action"] in ("stop", "resume_motion")):
            if device_id != "go2-real" or not go2_motion:
                raise HTTPException(403, "true Go2 motion is disabled")
            check_operator(request, admin=True)
        if payload["action"] in MOTION_CHECKS:
            if device_id != "go2-real":
                raise HTTPException(403, "Go2 SDK verification requires the real device")
            check_operator(request, admin=True)
        if device_id == "go2-real" and payload["action"] in ("stand", "crouch"):
            if not go2_posture:
                raise HTTPException(403, "true Go2 posture commands are disabled")
            check_operator(request, admin=True)
        if management is not None and not management.enabled(device_id) and not (device_id == "go2-real" and payload["action"] == "stop"):
            raise HTTPException(409, "device disabled in management")
        frame = await center.issue(payload)
        return {"device_id": frame.device_id, "request_id": frame.request_id, **frame.payload}

    return app


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--lab-plaintext", action="store_true")
    mode.add_argument("--tls-dir", type=Path)
    parser.add_argument("--api-token-file", type=Path)
    parser.add_argument("--admin-token-file", type=Path)
    parser.add_argument("--management-db", type=Path)
    parser.add_argument("--robot-certificate", type=Path)
    parser.add_argument("--staged-robot-certificate", type=Path)
    parser.add_argument("--demo-rotation-dir", type=Path)
    parser.add_argument("--rviz-frame", type=Path)
    parser.add_argument("--go2-camera-frame", type=Path)
    parser.add_argument("--go2-posture", action="store_true")
    parser.add_argument("--go2-motion", action="store_true")
    parser.add_argument("--baseline-policy", type=Path)
    parser.add_argument("--gateway-bind", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--gateway-port", type=int, default=48438)
    parser.add_argument("--gateway-ip", type=ipaddress.IPv4Address, required=True)
    parser.add_argument("--gateway-id", default="rk3588")
    parser.add_argument("--robot-id", default="go2-sim")
    parser.add_argument("--api-port", type=int, default=8000)
    args = parser.parse_args()
    if args.go2_motion and not args.go2_posture:
        parser.error("--go2-motion requires --go2-posture")
    if args.gateway_bind.is_unspecified or not all(valid_id(v) for v in (args.gateway_id, args.robot_id)):
        parser.error("explicit gateway bind address and valid IDs required")
    logging.basicConfig(level=logging.INFO, format="%(name)s %(message)s")
    def credential(path):
        if not path or path.stat().st_mode & 0o077:
            parser.error("secure mode requires private credential files")
        token = path.read_bytes().strip()
        if len(token) < 32 or any(byte < 33 or byte > 126 for byte in token):
            parser.error("token must be printable ASCII, at least 32 bytes")
        return token

    demo_rotation = None
    transport, token, admin_token, management = None, None, None, None
    if args.tls_dir:
        token = credential(args.api_token_file)
        transport = Transport(args.tls_dir, server=True)
    if args.management_db:
        if not transport:
            parser.error("management requires TLS")
        admin_token = credential(args.admin_token_file)
        if hmac.compare_digest(token, admin_token):
            parser.error("administrator and operator tokens must differ")
        from cloud.backend.management import Management
        management = Management(args.management_db, args.tls_dir / "ca.pem")
        management.bootstrap(args.robot_id, args.robot_certificate)
        if args.staged_robot_certificate:
            fingerprint = management.stage_certificate(args.robot_id, args.staged_robot_certificate.read_text())
            management.record("certificate_staged", device_id=args.robot_id, fingerprint=fingerprint)
            if args.demo_rotation_dir:
                demo_rotation = (args.demo_rotation_dir, fingerprint)
        if args.baseline_policy:
            management.bootstrap_policy(args.baseline_policy)
    center = Center(str(args.gateway_ip), args.gateway_id, args.robot_id, transport)
    app = create_app(center, str(args.gateway_bind), args.gateway_port, token,
                     management=management, admin_token=admin_token, demo_rotation=demo_rotation, rviz_frame=args.rviz_frame,
                     go2_camera_frame=args.go2_camera_frame, go2_posture=args.go2_posture, go2_motion=args.go2_motion)
    uvicorn.run(app, host="127.0.0.1", port=args.api_port)


if __name__ == "__main__":
    main()
