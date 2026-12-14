"""Session-scoped, opt-in mTLS receiver for a single external observation source."""
import asyncio
import hmac
import ipaddress
import os
import socket
import ssl
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from cloud.backend.demo_hub import Hub, identifier, read_report, register, timestamp, validate_report

MAX_SKEW_SECONDS = 120
# No free text, target, raw evidence, identity, verdict, or forwarding fields.
LIVE_FIELDS = {"demo_run_id", "request_id", "timestamp", "access_path", "result",
               "count", "data_mode", "device_id", "evidence_ref", "duration_ms"}


def reporter_token(*reserved):
    filename = os.getenv("EFW_REPORTER_FILE")
    if not filename:
        return None
    path = Path(filename)
    if not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("private reporter credential required")
    token = path.read_bytes().strip()
    if not 32 <= len(token) <= 256 or not all(33 <= b <= 126 for b in token) or token in reserved:
        raise ValueError("separate reporter credential required")
    return token


def receiver(hub, current_run, token, agent_id):
    """Expose only the active round and an authenticated append operation."""
    identifier(agent_id, "agent_id")
    if not token:
        raise ValueError("reporter credential required")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, redirect_slashes=False)

    def authenticate(request):
        auth = request.headers.getlist("authorization")
        if len(auth) != 1 or not hmac.compare_digest(auth[0].encode(), b"Bearer " + token):
            raise HTTPException(403, "reporter required")

    @app.get("/api/demo/report/session")
    def session(request: Request):
        authenticate(request)
        return JSONResponse(dict(demo_run_id=current_run(), device_id="go2-real", agent_id=agent_id,
                                 server_time=datetime.now(timezone.utc).isoformat()),
                            headers={"Cache-Control": "no-store"})

    @app.post("/api/demo/report")
    async def report(request: Request):
        authenticate(request)
        if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
            raise HTTPException(415, "application/json required")
        try:
            raw = await asyncio.wait_for(read_report(request), timeout=3)
            if not isinstance(raw, dict) or not raw.keys() <= LIVE_FIELDS:
                raise ValueError("invalid fields")
            raw.setdefault("count", 1)
            raw.setdefault("data_mode", "live")
            validate_report(raw)
            if raw["data_mode"] != "live" or raw["count"] != 1:
                raise ValueError("one live observation required")
            if raw["demo_run_id"] != current_run():
                raise HTTPException(409, "round changed")
            age = datetime.now(timezone.utc) - datetime.fromisoformat(timestamp(raw["timestamp"]))
            if abs(age.total_seconds()) > MAX_SKEW_SECONDS:
                raise HTTPException(422, "timestamp outside live window")
            saved = await asyncio.to_thread(hub.ingest, "reporter", dict(raw, evidence_source=agent_id))
        except asyncio.TimeoutError:
            raise HTTPException(408, "report timeout") from None
        except (ValueError, TypeError, RecursionError, OverflowError):
            raise HTTPException(422, "invalid or conflicting observation") from None
        return {key: saved[key] for key in ("demo_run_id", "request_id", "access_path", "event_id", "received_at")}

    return app


@contextmanager
def listen(app, bind, port, cert, key, ca):
    """Pre-bind one interface. Never share the operator application or its routes."""
    ip = ipaddress.IPv4Address(bind)
    if not ip.is_private or ip.is_unspecified or ip.is_multicast or ip.is_link_local or ip.is_reserved:
        raise ValueError("specific local or LAN address required")
    if Path(key).stat().st_mode & 0o077:
        raise ValueError("private TLS key required")
    config = uvicorn.Config(app, ssl_certfile=str(cert), ssl_keyfile=str(key), ssl_ca_certs=str(ca),
                            ssl_cert_reqs=ssl.CERT_REQUIRED, ssl_version=ssl.PROTOCOL_TLS_SERVER,
                            lifespan="off", ws="none", proxy_headers=False, access_log=False,
                            log_config=None, limit_concurrency=32, timeout_graceful_shutdown=4)
    config.load()
    config.ssl.minimum_version = ssl.TLSVersion.TLSv1_3
    with socket.socket() as sock:
        sock.bind((str(ip), port))
        server = uvicorn.Server(config)
        worker = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 5
            while not server.started:
                if not worker.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("report listener unavailable")
                time.sleep(.02)
            yield sock.getsockname()[1]
        finally:
            server.should_exit = True
            worker.join(6)


def configure_reports(app, demo, authenticate, token):
    """Attach to an existing demo or provide a receive-only view without hardware."""
    bind = os.environ["EFW_REPORT_BIND"]
    port = int(os.getenv("EFW_REPORT_PORT", "48443"))
    if not 1024 <= port <= 65535:
        raise ValueError("invalid report port")
    cert, key, ca = (os.environ["EFW_REPORT_" + name] for name in ("CERT", "KEY", "CLIENT_CA"))
    if not token:
        raise ValueError("EFW_REPORTER_FILE required")
    if demo is None:
        directory = Path(os.getenv("EFW_DEMO_DIR", ".run/ota-demo"))
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        hub = Hub(directory / "events.sqlite")
        run = uuid4().hex

        def authorize(request, role):
            if role != "viewer":
                raise HTTPException(403, "use the report listener")
            authenticate(request)

        register(app, hub, authorize)

        @app.get("/api/demo/state")
        def state(request: Request):
            authenticate(request)
            return dict(demo_run_id=run, guard_online=False, monitor_online=False, reports_only=True)
    else:
        hub = demo.hub

    api = receiver(hub, lambda: demo.run if demo else run, token, os.getenv("EFW_REPORT_AGENT", "cpe-agent"))

    @contextmanager
    def lifetime():
        try:
            with listen(api, bind, port, cert, key, ca):
                yield
        finally:
            if demo is None:
                hub.close()

    return lifetime
