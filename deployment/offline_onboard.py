"""Temporary local administrator view when the physical Go2 link is unavailable."""
from contextlib import contextmanager
import os
from pathlib import Path
import secrets
import socket
import tempfile
from threading import Thread
import time

import uvicorn

from cloud.backend.hil import Center, create_app
from cloud.backend.management import Management
from gateway.crypto.pki import create_ca


@contextmanager
def offline_onboard():
    if os.getenv("EFW_DEMO_PROXY") == "1":
        raise RuntimeError("offline view cannot launch the live OTA proxy")
    with tempfile.TemporaryDirectory(prefix="efw-onboard-view-") as directory, socket.socket() as sock:
        root = Path(directory)
        create_ca(root / "ca")
        store = Management(root / "admin.db", root / "ca/ca.pem")
        store.register("go2-real", "Unitree Go2")
        token = secrets.token_urlsafe(36)
        center = Center(os.environ["EFW_RK_HOST"], robot_id="go2-real")
        app = create_app(center, "127.0.0.1", 0, secrets.token_bytes(36),
                         management=store, admin_token=token.encode())
        # The application lifespan starts a gateway listener. Keep it off in this view.
        sock.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, lifespan="off", access_log=False, log_level="error"))
        worker = Thread(target=server.run, kwargs={"sockets":[sock]}, daemon=True)
        worker.start()
        try:
            deadline = time.monotonic() + 8
            while not server.started:
                if not worker.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("offline administrator view unavailable")
                time.sleep(.05)
            with app.state.report_lifetime():
                yield url, token
        finally:
            server.should_exit = True
            worker.join(timeout=5)
