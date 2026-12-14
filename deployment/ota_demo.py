"""Run the OTA panel separately when the original Go2 controller is unavailable."""
import argparse
import hmac
import logging
import os
import secrets
import socket
import subprocess
import tempfile
import threading
import time
from contextlib import contextmanager, nullcontext
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from cloud.backend.demo_reports import configure_reports, reporter_token
from cloud.backend.demo_service import attach_demo, configured_demo
from gateway.crypto.pki import write_new

FRONTEND = Path(__file__).resolve().parents[1] / "cloud/frontend"


def standalone(demo, admin, reporter):
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def authenticate(request, **kwargs):
        if not hmac.compare_digest(request.headers.get("authorization","").encode(), b"Bearer " + admin):
            raise HTTPException(401,"session required")
        return True

    @app.get("/")
    def panel():
        html = (FRONTEND / "index.html").read_text()
        html = html.replace('</head>', '<script defer src="/static/demo-entry.js"></script></head>')
        return HTMLResponse(html,headers={"Cache-Control":"no-store","Content-Security-Policy":
            "default-src 'self'; img-src 'self' blob:; base-uri 'none'; frame-ancestors 'none'"})

    app.mount("/static",StaticFiles(directory=FRONTEND/"assets"))
    attach_demo(app,demo,authenticate,reporter)
    app.state.report_lifetime = nullcontext
    if os.getenv("EFW_REPORT_BIND"):
        app.state.report_lifetime = configure_reports(app, demo, authenticate, reporter_token(admin, reporter))
    return app


@contextmanager
def serve(demo):
    admin = secrets.token_urlsafe(36).encode()
    reporter = secrets.token_urlsafe(36).encode()
    with tempfile.TemporaryDirectory(prefix="efw-report-",dir="/dev/shm") as tmp, socket.socket() as sock:
        path = Path(tmp)/"reporter"
        write_new(path,reporter,0o600)
        sock.bind(("127.0.0.1",0))
        url = "http://127.0.0.1:" + str(sock.getsockname()[1])
        app = standalone(demo,admin,reporter)
        server = uvicorn.Server(uvicorn.Config(app,access_log=False,log_level="warning",timeout_graceful_shutdown=2))
        worker = threading.Thread(target=server.run,kwargs={"sockets":[sock]},daemon=True)
        demo.nodes.start()
        worker.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                if not worker.is_alive():
                    raise RuntimeError("API startup failed")
                time.sleep(.05)
            if not server.started:
                raise TimeoutError("API startup")
            print(f"OTA console {url} | reporter credential file {path}",flush=True)
            with app.state.report_lifetime():
                yield url,admin.decode()
        finally:
            server.should_exit = True
            worker.join(6)
            demo.close()


def open_panel(page,url,admin):
    page.goto(url)
    page.evaluate("value => sessionStorage.setItem('efw-ota-session',value)", admin)
    page.reload()
    page.locator("#ota-panel").wait_for(state="visible")
    page.bring_to_front()


def edge(url,admin):
    from harness.acceptance.dashboard_live import EDGE, debug_endpoint, windows_local_appdata, sync_playwright
    with tempfile.TemporaryDirectory(prefix="efw-ota-",dir=windows_local_appdata(),ignore_cleanup_errors=True) as tmp:
        profile = subprocess.check_output(["wslpath","-w",tmp],text=True).strip()
        child = subprocess.Popen([str(EDGE),f"--user-data-dir={profile}","--remote-debugging-port=0",
            "--remote-debugging-address=127.0.0.1","--no-first-run","--no-default-browser-check",url],
            stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            with sync_playwright() as pw:
                browser = pw.chromium.connect_over_cdp(debug_endpoint(Path(tmp),child))
                page = next(t for t in browser.contexts[0].pages if t.url.rstrip("/") == url)
                open_panel(page,url,admin)
                print("Edge OTA panel ready",flush=True)
                while browser.is_connected() and not page.is_closed():
                    page.wait_for_timeout(500)
        finally:
            if child.poll() is None:
                child.terminate()


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO)
    with serve(configured_demo()) as (url,admin):
        edge(url,admin)


if __name__ == "__main__":
    main()
