"""Loopback only. Send synthetic observation records to an isolated Dashboard over mTLS."""
import http.client
import json
import os
import secrets
import socket
import ssl
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright

from deployment.offline_onboard import offline_onboard
from gateway.crypto.pki import create_ca, issue, subject_dns, write_new

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "harness/reports/console"


def run(root):
    ca = root / "ca"
    create_ca(ca)
    issue(ca, root / "server", "cloud", "reports")
    issue(ca, root / "observer", "robot", "observer")
    credential = secrets.token_urlsafe(36)
    write_new(root / "report", credential.encode(), 0o600)
    ctx = ssl.create_default_context(cafile=str(ca / "ca.pem"))
    ctx.load_cert_chain(root / "observer/cert.pem", root / "observer/key.pem")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    def request(body=None):
        # Connect to loopback only, with hostname verification against the ephemeral CA.
        with closing(http.client.HTTPSConnection(subject_dns("cloud", "reports"), port, context=ctx, timeout=4)) as conn:
            conn.sock = ctx.wrap_socket(socket.create_connection(("127.0.0.1", port), 4),
                                        server_hostname=conn.host)
            path = "/api/demo/report" if body else "/api/demo/report/session"
            conn.request("POST" if body else "GET", path, json.dumps(body) if body else None,
                         {"Content-Type": "application/json", "Authorization": "Bearer " + credential})
            with conn.getresponse() as response:
                assert response.status == 200, response.status
                return json.load(response)

    os.environ.update(EFW_RK_HOST="127.0.0.1", EFW_DEMO_PROXY="0", EFW_DEMO_DIR=str(root / "db"),
                      EFW_REPORT_BIND="127.0.0.1", EFW_REPORT_PORT=str(port),
                      EFW_REPORTER_FILE=str(root / "report"), EFW_REPORT_AGENT="local-fixture",
                      EFW_REPORT_CERT=str(root / "server/cert.pem"), EFW_REPORT_KEY=str(root / "server/key.pem"),
                      EFW_REPORT_CLIENT_CA=str(ca / "ca.pem"))
    runtime = ROOT / ".run/browser-runtime"
    env = dict(os.environ, LD_LIBRARY_PATH=str(runtime / "usr/lib/x86_64-linux-gnu"))
    if (runtime / "fonts.conf").exists():
        env["FONTCONFIG_FILE"] = str(runtime / "fonts.conf")
    with offline_onboard() as (url, token), sync_playwright() as pw:
        browser = pw.chromium.launch(env=env)
        page = browser.new_page(viewport=dict(width=1440, height=900))
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.goto(url)
        page.fill("#token", token)
        with page.expect_response(lambda r: "/api/demo/stream?" in r.url, timeout=8000):
            page.click("#login button")
        expect(page.locator("#op-origin")).to_contain_text("历史预检")
        expect(page.locator("#ota-launch")).to_be_hidden()
        page.click("#expand-ota")
        run_id = request()["demo_run_id"]
        for scene, path, result, text in ((0, "direct", "unreachable", "端口不可达"),
                                          (1, "guard", "denied", "访问被拒绝")):
            event = dict(demo_run_id=run_id, request_id="fixture-" + path, access_path=path,
                         result=result, duration_ms=8.25, timestamp=datetime.now(timezone.utc).isoformat())
            receipt = request(event)
            assert receipt == request(event)
            expect(page.locator("#op-agent")).to_contain_text(text, timeout=3500)
            expect(page.locator("#op-origin")).to_contain_text("实时上报")
            expect(page.locator(".op-values")).to_contain_text("8.25 ms")
            expect(page.locator(f'button[data-scene="{scene}"]')).to_have_attribute("aria-pressed", "true")
            expect(page.locator("#op-flow")).to_contain_text(event["request_id"])
            expect(page.locator("#op-live")).to_be_disabled()
            expect(page.locator("#op-manage")).to_be_disabled()
            assert page.locator("dialog").evaluate("el=>el.scrollWidth<=el.clientWidth")
            page.screenshot(path=OUTPUT / f"report-{path}-fixture.png")
        expect(page.locator("#op-result")).to_contain_text("暂无对应防火墙裁决")
        expect(page.locator("#op-stages .deny")).to_have_count(0)
        expect(page.locator(".op-values b").nth(3)).to_have_text("—")
        expect(page.locator("#op-flow > div")).to_have_count(3)
        page.click('button[data-scene="0"]')
        expect(page.locator("#op-agent")).to_contain_text("端口不可达")
        expect(page.locator(".op-values b").first).to_have_text("1")
        page.click("#op-history")
        expect(page.locator("#op-agent")).to_be_hidden()
        expect(page.locator("#op-origin")).to_contain_text("历史预检")
        assert not errors, errors
        browser.close()


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, patch.dict(os.environ):
        run(Path(tmp))
    print("PASS dashboard reporter (loopback mTLS + SSE + Chromium, synthetic observations)")


if __name__ == "__main__":
    main()
