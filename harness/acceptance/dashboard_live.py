"""Open a live read/controller view in an isolated Windows Edge profile."""

from contextlib import ExitStack
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

EDGE = Path("/mnt/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")


def windows_local_appdata():
    output = subprocess.check_output([
        "powershell.exe", "-NoProfile", "-NonInteractive", "-Command",
        "[Console]::WriteLine([Environment]::GetFolderPath('LocalApplicationData'))",
    ], text=True, timeout=10).strip()
    path = subprocess.check_output(["wslpath", "-u", output], text=True, timeout=5).strip()
    return Path(path) / "Temp"


def debug_endpoint(profile, process):
    port_file = profile / "DevToolsActivePort"
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if port_file.is_file():
            parts = port_file.read_text().splitlines()
            if len(parts) >= 2 and re.fullmatch(r"[0-9]{1,5}", parts[0]):
                return "http://127.0.0.1:" + parts[0]
        if process.poll() is not None:
            break
        time.sleep(.1)
    raise RuntimeError("Windows Edge debugging endpoint unavailable")


def install_browser_fullscreen(page):
    """Expose Edge window fullscreen control to the local demo page."""
    session = page.context.new_cdp_session(page)
    window_id = session.send("Browser.getWindowForTarget")["windowId"]
    initial = session.send("Browser.getWindowBounds", {"windowId": window_id})["bounds"]["windowState"]
    restore_state = initial if initial in ("normal", "maximized") else "maximized"

    def state():
        bounds = session.send("Browser.getWindowBounds", {"windowId": window_id})["bounds"]
        return bounds["windowState"] == "fullscreen"

    def toggle():
        if state():
            session.send("Browser.setWindowBounds", {"windowId": window_id, "bounds": {"windowState": "normal"}})
            if restore_state == "maximized":
                session.send("Browser.setWindowBounds", {"windowId": window_id, "bounds": {"windowState": "maximized"}})
        else:
            session.send("Browser.setWindowBounds", {"windowId": window_id, "bounds": {"windowState": "fullscreen"}})
        return state()

    page.expose_function("efwToggleBrowserFullscreen", toggle)
    page.expose_function("efwBrowserFullscreenState", state)


def open_dashboard(url, token, *, duration, administrator=False, onboard=False, motion=False, simulation=None, rviz=False):
    if not EDGE.is_file():
        raise RuntimeError("Microsoft Edge is unavailable on the Windows host")
    with tempfile.TemporaryDirectory(prefix="efw-dashboard-", dir=windows_local_appdata(),
                                     ignore_cleanup_errors=True) as home:
        profile = Path(home)
        win_profile = subprocess.check_output(["wslpath", "-w", str(profile)], text=True).strip()
        with (profile / "startup.log").open("wb") as log:
            process = subprocess.Popen(
                [str(EDGE), f"--user-data-dir={win_profile}", "--remote-debugging-port=0",
                 "--remote-debugging-address=127.0.0.1", "--no-first-run", "--no-default-browser-check", "--new-window", url],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
            )
        try:
            endpoint = debug_endpoint(profile, process)
            with sync_playwright() as playwright, ExitStack() as cleanup:
                browser = playwright.chromium.connect_over_cdp(endpoint, timeout=10000)
                try:
                    pages = [page for context in browser.contexts for page in context.pages]
                    page = next((page for page in pages if page.url.startswith(url)), None)
                    if page is None:
                        page = browser.contexts[0].new_page()
                        page.goto(url)
                    install_browser_fullscreen(page)
                    if simulation:
                        from deployment.dashboard_tabs import pair_tabs
                        simulation_url, simulation_token = simulation
                        sim_page = page.context.new_page()
                        install_browser_fullscreen(sim_page)
                        sim_page.goto(simulation_url)
                        pair_tabs(sim_page, page)
                        sim_page.get_by_label("访问令牌").fill(simulation_token)
                        sim_page.get_by_role("button", name="登录").click()
                        expect(sim_page.locator("#identity")).to_have_text("管理员")
                        expect(sim_page.locator("#rviz-live-image")).to_have_js_property("complete", True)
                        expect(sim_page.locator("#rviz-live-image")).to_be_visible(timeout=60000)
                        expect(sim_page.locator("#screen-links")).to_have_text("2 / 2", timeout=45000)
                        page.bring_to_front()
                    field = page.get_by_label("访问令牌")
                    expect(field).to_be_visible()
                    field.evaluate("(element, secret) => {element.value = secret;}", token)
                    page.get_by_role("button", name="登录").click()
                    expect(page.locator("#identity")).to_have_text("管理员" if administrator else "操作员")
                    expect(page.locator("#cloud-link")).to_have_text("TLSv1.3 · 双向认证", timeout=18000)
                    if onboard:
                        expect(page.locator("#screen-links")).to_have_text("1 / 1", timeout=24000)
                        expect(page.locator("#robot-link")).to_have_text("机内以太网 · 请求签名认证", timeout=24000)
                        expect(page.locator("#go2-camera-image")).to_be_visible(timeout=24000)
                        expect(page.locator("#go2-camera-image")).to_have_attribute("src", re.compile("^blob:"))
                        move = expect(page.locator('[data-command="move"]'))
                        if motion:
                            expect(page.locator("#go2-motion-note")).to_be_visible()
                        else:
                            move.to_be_disabled()
                    else:
                        expect(page.locator("#robot-link")).to_have_text("仿真 TCP 链路 · TLSv1.3 双向认证", timeout=24000)
                        expect(page.locator("#device-state")).to_contain_text("12", timeout=24000)
                    if administrator and not onboard:
                        if rviz:
                            expect(page.locator("#screen-links")).to_have_text("2 / 2", timeout=45000)
                            page.wait_for_function("() => document.querySelector('#rviz-live-image')?.naturalWidth > 0", timeout=60000)
                        expect(page.locator("#certificate-list").get_by_text("待激活", exact=True)).to_be_visible()
                        page.locator("#certificates").scroll_into_view_if_needed()
                    if administrator and rviz and not onboard and os.getenv("EFW_OFFLINE_ONBOARD_TAB") == "1":
                        from deployment.dashboard_tabs import pair_tabs
                        from deployment.offline_onboard import offline_onboard
                        offline_url, offline_token = cleanup.enter_context(offline_onboard())
                        offline = page.context.new_page()
                        install_browser_fullscreen(offline)
                        offline.goto(offline_url)
                        pair_tabs(page, offline)
                        offline.get_by_label("访问令牌").fill(offline_token)
                        offline.get_by_role("button", name="登录").click()
                        expect(offline.locator("#identity")).to_have_text("管理员")
                        expect(offline.locator("#device option[value=peer-scene]")).to_have_count(1)
                        expect(offline.locator("#screen-robot")).to_have_text("离线")
                    page.bring_to_front()
                    print(f"Dashboard open in Windows Edge: {url}; authenticated {'administrator' if administrator else 'operator'}; Go2 online", flush=True)
                    deadline = float("inf") if duration is None else time.monotonic() + duration
                    while browser.is_connected() and not page.is_closed() and time.monotonic() < deadline:
                        page.wait_for_timeout(1000)
                finally:
                    if browser.is_connected():
                        browser.close()
        except Exception as error:
            raise RuntimeError(str(error).replace(token, "[operator]")) from None
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(timeout=8)
