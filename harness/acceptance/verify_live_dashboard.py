"""Exercise the open operator Dashboard against the live Go2 simulation."""

import re
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from harness.acceptance.dashboard_live import windows_local_appdata
from harness.acceptance.hil import get_state


def operator_token():
    for cmdline in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            arguments = cmdline.read_bytes().split(b"\0")
        except (OSError, PermissionError):
            continue
        if b"cloud.backend.hil" in arguments and b"--api-token-file" in arguments:
            index = arguments.index(b"--api-token-file")
            return Path(arguments[index + 1].decode()).read_text().strip()
    raise RuntimeError("live Cloud Center operator token unavailable")


def position(page):
    value = page.locator("#device-state dd").nth(1).inner_text()
    match = re.fullmatch(r"(-?\d+(?:\.\d+)?) m", value)
    return float(match[1]) if match else None


def wait_for(predicate, label, timeout=15):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = predicate()
        if value:
            return value
        time.sleep(.2)
    raise RuntimeError(f"timed out waiting for {label}")


def main():
    profiles = sorted(windows_local_appdata().glob("efw-dashboard-*/DevToolsActivePort"),
                      key=lambda item: item.stat().st_mtime, reverse=True)
    if not profiles:
        raise RuntimeError("open Windows Edge Dashboard unavailable")
    port = profiles[0].read_text().splitlines()[0]
    with sync_playwright() as playwright:
        browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
        try:
            page = next(page for context in browser.contexts for page in context.pages
                        if page.url.startswith("http://127.0.0.1:") and page.locator("#device-state").count())
            if page.locator("#login").is_visible():
                page.get_by_label("访问令牌").fill(operator_token())
                page.get_by_role("button", name="登录").click()
            wait_for(lambda: page.locator("#identity").inner_text() == "操作员", "operator login")
            token = operator_token()
            url = page.url.rstrip("/")

            def snapshot():
                return get_state(url, token)["state"]

            def click(action):
                previous = page.locator("#feedback").inner_text()
                page.locator(f'[data-command="{action}"]').click()
                feedback = wait_for(lambda: page.locator("#feedback").inner_text()
                                    if page.locator("#feedback").inner_text() != previous else None,
                                    f"{action} response", 15)
                if "指令已返回" not in feedback:
                    raise RuntimeError(f"{action} failed: {feedback}")
                return feedback.rsplit(" · ", 1)[-1]

            ids = [click("crouch")]
            time.sleep(.6)
            crouched = snapshot()
            ids.append(click("stand"))
            time.sleep(.6)
            standing = snapshot()
            thigh = "FL_thigh_joint"
            joint_delta = crouched["joint_positions_rad"][thigh] - standing["joint_positions_rad"][thigh]
            if joint_delta < .12:
                raise RuntimeError(f"crouch posture change too small: {joint_delta:.3f} rad")

            ids.extend((click("turn-left"), click("turn-right")))
            before = snapshot()["position_m"]["x"]
            ids.append(click("move"))
            after = snapshot()["position_m"]["x"]
            if after - before < .12:
                raise RuntimeError(f"Go2 forward displacement too small: {after - before:.3f} m")
            ids.append(click("stop"))
            displayed = wait_for(lambda: position(page) if position(page) is not None
                                 and abs(position(page) - after) < .04 else None,
                                 "Dashboard position refresh", 12)
            print(f"PASS Dashboard crouch/stand/left/right/forward/stop; thigh delta={joint_delta:.3f} rad; "
                  f"Go2 X {before:.3f}->{after:.3f} m; Dashboard X={displayed:.3f} m; request_ids={','.join(ids)}",
                  flush=True)
        finally:
            # The Edge instance belongs to the live demo runner. Leaving this
            # CDP connection is handled by sync_playwright without closing Edge.
            pass


if __name__ == "__main__":
    main()
