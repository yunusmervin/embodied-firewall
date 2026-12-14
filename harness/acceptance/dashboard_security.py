"""Local Chromium exercise using the real lab API and temporary private stores."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from deployment.security_lab import create_lab
from harness.acceptance.dashboard_selection import FRONTEND, ROOT


def main():
    env = os.environ.copy()
    runtime = ROOT / ".run/browser-runtime"
    env["LD_LIBRARY_PATH"] = str(runtime / "usr/lib/x86_64-linux-gnu") + ":" + env.get("LD_LIBRARY_PATH", "")
    if (runtime / "fonts.conf").exists():
        env["FONTCONFIG_FILE"] = str(runtime / "fonts.conf")
    with TemporaryDirectory() as tmp, sync_playwright() as runner:
        client = TestClient(create_lab(Path(tmp), "fixture"))
        browser = runner.chromium.launch(env=env)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def respond(route):
            req = route.request
            path = urlsplit(req.url).path
            if path == "/":
                return route.fulfill(path=FRONTEND / "index.html")
            if path.startswith("/static/"):
                return route.fulfill(path=FRONTEND / "assets" / path.removeprefix("/static/"))
            if path in ("/api/dashboard", "/api/security-lab/normal"):
                res = client.request(req.method, path, content=req.post_data,
                                     headers={"authorization":req.headers["authorization"]})
                return route.fulfill(status=res.status_code, json=res.json())
            return route.fulfill(status=404, json={})

        page.route("**/*", respond)
        page.goto("http://localhost/")
        page.fill("#token", "fixture")
        page.click("#login button")
        panel = page.locator("#security-lab")
        expect(panel).to_be_visible()
        expect(panel.locator("button")).to_have_count(1)
        expect(panel).not_to_contain_text("异常演练")
        expect(page.locator("#lab-state")).to_have_text("等待定位")
        page.click("#lab-run")
        expect(page.locator("#lab-result")).to_contain_text("本机样本 8/8 通过")
        expect(page.locator("#lab-streams tr")).to_have_count(10)
        for label in ("激光点云","采集图","前视视频"):
            row = page.locator("#lab-streams tr").filter(has_text=label)
            expect(row.locator("td").nth(2)).to_have_text("—")
            for value in ("上行","通过"):
                expect(row).to_contain_text(value)
        expect(page.locator("#lab-streams tr").filter(has_text="控制指令")).to_contain_text("下行")
        expect(page.locator("#lab-crypto")).to_have_text("等待网关连接")
        expect(page.locator("#lab-sent")).to_have_text("—")
        expect(page.locator("#lab-received")).to_have_text("—")
        for width in (1440, 390):
            page.set_viewport_size({"width":width,"height":900})
            assert panel.evaluate("el=>el.scrollWidth<=el.clientWidth+1")
            assert page.locator("#lab-map").bounding_box()["height"] >= 280
        page.click("#logout")
        expect(panel).to_be_hidden()
        assert not errors, errors
        browser.close()
        print("Dashboard security lab passed")


if __name__ == "__main__":
    main()
