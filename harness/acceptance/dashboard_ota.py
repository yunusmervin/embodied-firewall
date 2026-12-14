"""Local UI-only regression. Chromium routes every request to in-memory fixtures."""

import json
import os
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

from harness.acceptance.dashboard_selection import FRONTEND, ROOT


def main():
    env = os.environ.copy()
    runtime = ROOT / ".run/browser-runtime"
    env["LD_LIBRARY_PATH"] = str(runtime / "usr/lib/x86_64-linux-gnu") + ":" + env.get("LD_LIBRARY_PATH", "")
    if (runtime / "fonts.conf").exists():
        env["FONTCONFIG_FILE"] = str(runtime / "fonts.conf")
    with sync_playwright() as runner:
        browser = runner.chromium.launch(env=env)
        page = browser.new_page(viewport={"width": 1600, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        dashboard = dict(admin=True, devices=[dict(id="go2-real", managed=True, online=True, enabled=True)],
                         mode="onboard", gateway=dict(online=True), events=[], policy_history=[], certificates=[])
        state = dict(guard_online=True, monitor_online=False, isolated=True, trusted=True,
                     policies=[], policy=None, demo_run_id="isolated", endpoint="fixture")
        historical = dict(data_mode="history", source="reporter", event_type="test", access_path="direct",
                          timestamp="2026-01-02T12:00:00Z", count=1, evidence_ref="<unsafe>", result="reachable")
        history = dict(demo_run_id="archive", events=[historical], runs=["archive"], metrics={})
        current = dict(demo_run_id="isolated", runs=["archive", "isolated"], metrics={}, events=[])

        def respond(route):
            req = route.request
            url = urlsplit(req.url)
            if url.path == "/":
                return route.fulfill(path=FRONTEND / "index.html")
            if url.path.startswith("/static/"):
                return route.fulfill(path=FRONTEND / "assets" / url.path.removeprefix("/static/"))
            if req.headers.get("authorization") != "Bearer fixture":
                return route.fulfill(status=403, json={})
            if url.path == "/api/dashboard":
                return route.fulfill(json=dashboard)
            path = url.path.removeprefix("/api/demo/")
            if path == "state":
                return route.fulfill(json=state)
            if path in ("events", "stream"):
                selected = parse_qs(url.query)["run_id"][0]
                snapshot = current if selected == "isolated" else history
                if path == "stream":
                    return route.fulfill(content_type="text/event-stream", body="data: "+json.dumps(snapshot)+"\n\n")
                return route.fulfill(json=snapshot)
            if path == "policy":
                payload = req.post_data_json
                status = {"save": "draft", "publish": "published", "deploy": "received"}[payload["operation"]]
                state["policies"] = [dict(policy=payload["policy"], status=status)]
                return route.fulfill(json={"status": status})
            if path == "check" and req.post_data_json == {"kind": "anonymous"}:
                current["events"] = [dict(event_type="decision", source="guard", data_mode="live",
                                          access_path="guard", action="precheck", result="denied", forwarded=False,
                                          reason="authentication_required", request_id="fixture-event",
                                          device_id="rk3588", evidence_source="WSL")]
                current["metrics"].update(unauthorized=1,requests=1, block_rate=1, blocked=1, illegal_forwarded=0)
                return route.fulfill(json={"result": "denied"})
            return route.abort()

        page.route("**/*", respond)
        page.goto("http://localhost/")
        page.fill("#token", "fixture")
        page.click("#login button")
        page.click("#ota-launch")
        expect(page.locator("#ota-isolated")).to_be_visible()
        expect(page.locator('[data-check="direct"]')).to_be_disabled()
        expect(page.locator("#ota-kpis")).to_contain_text("—")
        page.click("#ota-policy")
        page.click("#ota-save")
        page.click("#ota-publish")
        page.click("#ota-deploy")
        expect(page.locator("#ota-history")).to_contain_text("已接收")
        expect(page.locator("#ota-active")).to_contain_text("等待生效确认")
        state.update(policy=state["policies"][0]["policy"])
        state["policies"][0]["status"] = "active"
        page.click("#ota-demo")
        page.click('[data-check="anonymous"]')
        expect(page.locator("#ota-log")).to_contain_text("fixture-event")
        expect(page.locator("#ota-log")).to_contain_text("数据中心")
        expect(page.locator("#ota-log")).to_contain_text("具身防火墙")
        expect(page.locator("#ota-compare")).to_contain_text("OTA-001")
        expect(page.locator("#ota-deny")).to_be_visible()
        for width in (1920, 1600, 1366):
            page.set_viewport_size({"width": width, "height": round(width*9/16)})
            assert page.evaluate("document.getElementById('ota-panel').scrollWidth <= window.innerWidth")
        page.select_option("#ota-run", "archive")
        expect(page.locator("#ota-outcome")).to_contain_text("未参与")
        expect(page.locator("#ota-evidence")).to_contain_text("<unsafe>")
        expect(page.locator("#ota-evidence unsafe")).to_have_count(0)
        expect(page.locator("#ota-evidence")).to_contain_text("Root 证据—")
        expect(page.locator('[data-check="anonymous"]')).to_be_disabled()
        page.click("#ota-control")
        expect(page.locator("#ota-panel")).to_be_hidden()
        expect(page.locator("#devices")).to_be_visible()
        expect(page.locator("#op-origin")).to_have_attribute("data-source", "REAL", timeout=12000)
        expect(page.locator("#op-result")).to_contain_text("未转发",timeout=12000)
        expect(page.locator("#op-policy")).to_contain_text("v1")
        expect(page.locator("#event-list")).to_contain_text("authentication_required")
        expect(page.locator("#event-list details")).to_contain_text("具身防火墙")
        report = dict(source="reporter", data_mode="live", access_path="guard", result="denied",
                      event_type="test", count=1, timestamp="2026-01-02T12:00:00Z",
                      evidence_source="local-fixture", request_id="other")
        current["live_reports"] = {"direct": None, "guard": report}
        current["latest"] = {"reporter": report}
        current["metrics"]["guard_requests"] = 1
        expect(page.locator("#op-agent")).to_contain_text("访问被拒绝", timeout=12000)
        expect(page.locator("#op-result")).to_contain_text("暂无对应防火墙裁决")
        expect(page.locator("#op-stages .deny")).to_have_count(0)
        report["request_id"] = "fixture-event"
        current["report_decision"] = current["events"][0]
        expect(page.locator("#op-result")).to_contain_text("未转发", timeout=12000)
        expect(page.locator("#op-stages .deny")).to_have_text("身份鉴权")
        current.update(live_reports={}, latest={}, report_decision=None)
        state["guard_online"] = False
        expect(page.locator("#op-origin")).to_contain_text("离线",timeout=12000)
        page.click("#logout")
        expect(page.locator("#ota-launch")).to_be_hidden()
        page.evaluate("otaPanel.init('fixture'); otaPanel.open()")
        expect(page.locator("#ota-control")).to_be_disabled()
        expect(page.locator("#ota-back")).to_be_hidden()
        assert not errors, errors
        browser.close()
        print("PASS OTA dashboard (local Chromium with API fixtures only)")


if __name__ == "__main__":
    main()
