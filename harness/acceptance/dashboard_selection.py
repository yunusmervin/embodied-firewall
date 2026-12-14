"""Local Chromium regression for device selection with simulated API responses."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from deployment.dashboard_tabs import pair_tabs
from deployment.offline_onboard import offline_onboard

ROOT = Path(__file__).resolve().parents[2]
FRONTEND = ROOT / "cloud/frontend"


def main():
    env = os.environ.copy()
    libs = ROOT / ".run/browser-runtime/usr/lib/x86_64-linux-gnu"
    if libs.is_dir():
        env["LD_LIBRARY_PATH"] = str(libs) + ":" + env.get("LD_LIBRARY_PATH", "")
    with sync_playwright() as runner:
        browser = runner.chromium.launch(env=env)
        page = browser.new_context().new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.route("**/*", lambda route: route.abort())
        page.route("http://localhost/", lambda route: route.fulfill(path=FRONTEND / "index.html"))
        page.route("**/static/dashboard.js*", lambda route: route.fulfill(path=FRONTEND / "assets/dashboard.js"))
        page.route("**/static/dashboard.css*", lambda route: route.fulfill(path=FRONTEND / "assets/dashboard.css"))
        robot = dict(id="go2-sim", label="Go2", enabled=True, managed=True, online=True)
        gateway = dict(online=True, tls="TLSv1.3", robot_tls="TLSv1.3", confirmed={"policy_version": 7})
        state = dict(admin=True, devices=[robot], gateway=gateway, events=[], policy_history=[], certificates=[])
        page.route("**/api/dashboard", lambda route: route.fulfill(json=state))
        page.goto("http://localhost/")
        page.fill("#token", "fixture")
        page.click("#login button")
        expect(page.locator("#screen-links")).to_have_text("2 / 2")
        page.select_option("#device", "go2-real")
        for _ in range(2):
            for name in ("screen-robot", "robot-platform-status"):
                expect(page.locator("#" + name)).to_have_text("未连接")
            for name in ("screen-links", "screen-policy", "screen-blocked", "active-version"):
                expect(page.locator("#" + name)).to_have_text("—")
            for name in ("cloud-link", "robot-link"):
                expect(page.locator("#" + name)).to_have_text("未建立")
            for name in ("events", "policy", "certificates", "firewall", "rviz-display", "security-acceptance"):
                expect(page.locator("#" + name)).to_be_hidden()
            expect(page.locator("[data-command]:enabled")).to_have_count(0)
            page.evaluate("refresh()")
        page.select_option("#device", "go2-sim")
        expect(page.locator("#screen-links")).to_have_text("2 / 2")
        expect(page.locator("#screen-policy")).to_have_text("v7")
        expect(page.locator("#events")).to_be_visible()
        # Exercise the fallback with independent sessions and no gateway listener.
        os.environ.setdefault("EFW_RK_HOST", "127.0.0.1")
        with offline_onboard() as (url, credential):
            sim_tab = page.context.new_page()
            sim_tab.route("**/*", lambda route: route.abort())
            sim_tab.route("http://127.0.0.1:48010/", lambda route: route.fulfill(path=FRONTEND / "index.html"))
            sim_tab.route("**/static/dashboard.js*", lambda route: route.fulfill(path=FRONTEND / "assets/dashboard.js"))
            for asset in ("operations.js","operations.css","dashboard.css", "ota-panel.css", "ota-panel.js", "ota-evidence.json"):
                sim_tab.route("**/static/" + asset + "*", lambda route, request, name=asset: route.fulfill(path=FRONTEND / "assets" / name))
            sim_tab.route("**/api/dashboard", lambda route: route.fulfill(json=state))
            sim_tab.goto("http://127.0.0.1:48010/")
            real_tab = page.context.new_page()
            real_tab.goto(url)
            pair_tabs(sim_tab, real_tab)
            for tab,secret in ((sim_tab,"fixture"), (real_tab,credential)):
                tab.fill("#token",secret)
                tab.click("#login button")
                expect(tab.locator("#device option[value=peer-scene]")).to_have_count(1)
            real_tab.reload()
            expect(real_tab.locator("#device option[value=peer-scene]")).to_have_text("Go2 仿真 · RViz")
            real_tab.select_option("#device","peer-scene")
            expect(real_tab.locator("#device")).to_have_value("go2-real")
            sim_tab.select_option("#device","peer-scene")
            expect(sim_tab.locator("#device")).to_have_value("go2-sim")
            for tab in (real_tab, sim_tab):
                expect(tab.locator("#ota-validation")).to_be_visible()
                expect(tab.locator("#ota-archive-rows tr")).to_have_count(3)
                expect(tab.locator("#op-origin")).to_have_attribute("data-source", "HISTORICAL")
                expect(tab.locator("#op-origin")).to_contain_text("历史预检")
                tab.click("#expand-ota")
                tab.click("#op-replay")
                expect(tab.locator("#op-origin")).to_have_attribute("data-source", "REPLAY")
                expect(tab.locator("#op-origin")).to_contain_text("预检回放")
                tab.keyboard.press("Escape")
                expect(tab.locator("#workspace > #ota-validation")).to_be_visible()
            real_tab.click("#ota-review")
            expect(real_tab.locator("#ota-archive-rows tr")).to_have_count(3)
            expect(real_tab.locator("#ota-archive-metrics")).to_contain_text("违规转发0 次")
            expect(real_tab.locator("#security-acceptance")).to_be_hidden()
            expect(real_tab.locator("#ota-launch")).to_be_hidden()
            real_tab.close()
            sim_tab.close()
        page.bring_to_front()
        # Two loopback origins reproduce the paired launcher's session storage.
        sim = "http://127.0.0.1:48111"
        real = "http://127.0.0.1:48112"
        for origin, peer in ((sim, real), (real, sim)):
            page.route(origin + "/", lambda route: route.fulfill(path=FRONTEND / "index.html"))
            page.goto(origin)
            page.evaluate("""peer => {
                sessionStorage.setItem("efw-demo-admin", "fixture");
                sessionStorage.setItem("efw-peer", peer);
            }""", peer)
        page.goto(sim)
        expect(page.locator("#screen-links")).to_have_text("2 / 2")
        expect(page.locator('#device option[value="go2-real"]')).to_have_count(0)
        robot.update(id="go2-real")
        state.update(mode="onboard", controller=None, onboard_link="authenticated")
        gateway.update(robot_tls=None, confirmed={"policy_version": 3})
        page.select_option("#device", "peer-scene")
        page.wait_for_url(real + "/")
        expect(page.locator("#security-acceptance")).to_be_hidden()
        expect(page.locator("#go2-security")).to_be_visible()
        expect(page.locator("#security-lab")).to_be_hidden()
        expect(page.locator("#go2-streams tr")).to_have_count(10)
        for label in ("激光点云", "采集图", "前视视频"):
            row = page.locator("#go2-streams tr").filter(has_text=label)
            expect(row).to_contain_text("上行")
            expect(row.locator("td").nth(2)).to_have_text("—")
        expect(page.locator("#go2-streams tr").filter(has_text="控制指令")).to_contain_text("下行")
        expect(page.locator("#go2-map-version")).to_have_text("")
        expect(page.locator("#screen-policy")).to_have_text("v3")
        expect(page.locator("#screen-links")).to_have_text("1 / 1")
        expect(page.locator("#robot-link")).to_contain_text("请求签名认证")
        expect(page.locator("#screen-robot")).to_have_text("离线")
        expect(page.locator("#robot-platform-status")).to_have_text("离线")
        rule = dict(role="cloud", subject="cloud", target="go2-real",
                    commands=["status", "move_forward", "stand", "hello"],
                    max_speed=.1, max_yaw=.6, max_duration_ms=1200)
        state["policy_history"] = [dict(version=3, acknowledged=True, rules=[rule])]
        robot["state"] = {"motion": {"ready_for_walk": True, "stationary": True}}
        state.update(controller="online")
        page.evaluate("refresh()")
        expect(page.locator("#screen-robot")).to_have_text("在线")
        enabled = page.locator("[data-command]:enabled")
        expect(enabled).to_have_count(1)
        expect(enabled).to_have_attribute("data-command", "status")
        state.update(go2_motion=True, go2_posture=True)
        page.evaluate("refresh()")
        expect(enabled).to_have_count(15)
        expect(page.locator('[data-command="move"]')).to_be_enabled()
        expect(page.locator('[data-command="move-back"].policy-denied')).to_be_enabled()
        expect(page.locator('[data-command="hello"]')).to_be_enabled()
        page.locator('#policy-actions input[value="hello"]').uncheck()
        expect(page.locator('[data-command="hello"]')).to_be_enabled()
        rule["commands"].remove("hello")
        page.evaluate("refresh()")
        expect(page.locator('[data-command="hello"].policy-denied')).to_be_enabled()
        sent = []

        def deny(route):
            sent.append(route.request.post_data_json)
            state["events"].insert(0, dict(seq=1, event="command_result", device_id="go2-real",
                                           request_id="fixture-denied", action="hello", reason="denied"))
            route.fulfill(json={"ok": False, "error": "denied"})

        page.route("**/devices/go2-real/commands", deny)
        audit = page.locator("#firewall-audit")
        normal = audit.evaluate("n => getComputedStyle(n).color")
        page.click('[data-command="hello"]')
        expect(page.locator("#feedback")).to_contain_text("策略拒绝")
        assert sent == [{"action": "hello"}]
        expect(audit).to_have_css("transform", "matrix(1.5, 0, 0, 1.5, 0, 0)")
        expect(audit).to_have_text("网关拒绝")
        assert page.locator("#go2-demo-group button").evaluate_all(
            """nodes => nodes.every(n => getComputedStyle(n, '::after').content === 'none')""")
        assert audit.evaluate("n => n.getAnimations()[0].effect.getComputedTiming().activeDuration") == 7000
        page.evaluate("window.firstFlash = denialFlash")
        page.evaluate("refresh()")
        assert page.evaluate("firstFlash === denialFlash")
        page.evaluate("firstFlash.finished")
        assert audit.evaluate("n => n.getAnimations().length") == 0
        expect(audit).to_have_css("transform", "none")
        expect(audit).to_have_css("color", "rgb(193, 18, 31)")
        success = dict(event="command_result", ok=True, device_id="go2-sim", seq=2, action="status")
        state["events"].insert(0, success)
        page.evaluate("refresh()")
        expect(audit).to_have_css("color", "rgb(193, 18, 31)")
        state["events"].insert(0, dict(success, device_id="go2-real", seq=3))
        page.evaluate("refresh()")
        expect(audit).to_have_css("color", normal)
        state["events"].insert(0, dict(state["events"][-1], seq=4, request_id="second"))
        page.evaluate("refresh()")
        assert page.evaluate("firstFlash !== denialFlash")
        robot["state"]["motion"]["stationary"] = False
        page.evaluate("refresh()")
        expect(page.locator('[data-command="move"]')).to_be_disabled()
        robot.update(id="go2-sim")
        rule.update(target="go2-sim", commands=["move"])
        state["policy_history"][0]["version"] = 7
        state.update(mode="simulation")
        gateway.update(robot_tls="TLSv1.3", confirmed={"policy_version": 7})
        page.select_option("#device", "peer-scene")
        page.wait_for_url(sim + "/")
        expect(page.locator("#screen-policy")).to_have_text("v7")
        expect(page.locator("#robot-link")).to_contain_text("仿真 TCP")
        expect(page.locator('[data-command="move"].policy-denied')).to_be_enabled()
        expect(page.locator('[data-command="turn-left"]:not(.policy-denied)')).to_be_enabled()
        expect(page.locator('[data-command="status"].policy-denied')).to_be_enabled()
        assert not errors, errors
        browser.close()
        print("PASS Dashboard device selection (Chromium, simulated API)")


if __name__ == "__main__":
    main()
