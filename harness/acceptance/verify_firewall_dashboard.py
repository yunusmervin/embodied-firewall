"""Verify that the Dashboard shows a real gateway policy denial."""

import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from harness.acceptance.dashboard_live import windows_local_appdata
from harness.acceptance.hil import get_state
from harness.acceptance.verify_live_dashboard import operator_token


def main():
    profiles = sorted(windows_local_appdata().glob("efw-dashboard-*/DevToolsActivePort"),
                      key=lambda item: item.stat().st_mtime, reverse=True)
    if not profiles:
        raise RuntimeError("open Dashboard unavailable")
    port = profiles[0].read_text().splitlines()[0]
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        try:
            page = next(page for context in browser.contexts for page in context.pages
                        if page.url.startswith("http://127.0.0.1:") and page.locator("#device-state").count())
            url = page.url.rstrip("/")
            secret = operator_token()
            page.reload()
            page.get_by_label("访问令牌").fill(secret)
            page.get_by_role("button", name="登录").click()
            expect(page.locator("#identity")).to_have_text("操作员")
            expect(page.locator("#firewall-test")).to_be_enabled(timeout=20000)
            expect(page.locator("#policy-source")).to_contain_text("参数来自已下发策略")
            expect(page.locator("#policy-speed")).to_have_text("0.3 m/s")
            expect(page.locator("#policy-yaw")).to_have_text("0.6 rad/s")
            expect(page.locator("#policy-duration")).to_have_text("1200 ms")
            logdir = max((Path("harness/reports/local")).glob("hil-three-nodes-*"),
                         key=lambda path: path.stat().st_mtime)
            request_ids = []
            for kind, label in (("speed", "平移超限"), ("yaw", "转向超限"), ("duration", "时长超限")):
                before = get_state(url, secret)["state"]["position_m"]["x"]
                with page.expect_response(lambda response: response.url.endswith("/devices/go2-sim/commands")
                                          and response.request.method == "POST") as pending:
                    page.locator(f'[data-firewall-test="{kind}"]').click()
                result = pending.value.json()
                if result.get("ok") is not False or result.get("error") != "denied":
                    raise RuntimeError(f"{kind} was not denied: {result.get('error', 'accepted')}")
                request_id = result["request_id"]
                request_ids.append(request_id)
                expect(page.locator("#firewall-verdict")).to_have_text("已拦截")
                expect(page.locator("#firewall-request")).to_have_text(request_id)
                expect(page.locator("#firewall-case")).to_have_text(label)
                expect(page.locator("#event-list tr.blocked").first).to_contain_text(request_id)
                time.sleep(.4)
                after = get_state(url, secret)["state"]["position_m"]["x"]
                if abs(after - before) > .03:
                    raise RuntimeError(f"robot moved after {kind} denial: {after - before:.3f} m")
                gateway = (logdir / "gateway.txt").read_text()
                adapter = (logdir / "adapter.txt").read_text()
                decisions = [line.replace(" ", "").lower() for line in gateway.splitlines()
                             if request_id in line and '"event":"policy_decision"' in line.replace(" ", "")]
                if not decisions or not any('"allowed":false' in line for line in decisions):
                    raise RuntimeError(f"gateway policy denial absent for {kind}")
                if request_id in adapter:
                    raise RuntimeError(f"denied {kind} request reached robot adapter")
            page.reload()
            page.get_by_label("访问令牌").fill(secret)
            page.get_by_role("button", name="登录").click()
            expect(page.locator("#firewall-verdict")).to_have_text("已拦截")
            expect(page.locator("#firewall-request")).to_have_text(request_ids[-1])
            screenshot = Path(".run/policy-dashboard.png")
            page.screenshot(path=str(screenshot), full_page=True)
            page.locator("#firewall").scroll_into_view_if_needed()
            print(f"PASS gateway denied speed/yaw/duration; request_ids={','.join(request_ids)}; "
                  f"Dashboard policy, verdict and audit visible; screenshot={screenshot}", flush=True)
        finally:
            # Keep the shared Edge demo running after this CDP check.
            pass


if __name__ == "__main__":
    main()
