"""Reuse the isolated Edge tab owned by the running simulation launcher."""

import json
import re
import subprocess
import time
from pathlib import Path

from playwright.sync_api import Error, sync_playwright


def edge_session():
    for parent in Path("/proc").glob("[0-9]*"):
        try:
            args = (parent / "cmdline").read_bytes().split(b"\0")
            paired = args[1:3] == [b"-m", b"harness.acceptance.go2_live"]
            if not paired and (args[1:3] != [b"-m", b"harness.acceptance.hil"] or b"--open-dashboard" not in args):
                continue
            children = (parent / "task" / parent.name / "children").read_text().split()
            for pid in children:
                cmd = Path(f"/proc/{pid}/cmdline").read_text().rstrip("\0").split("\0")
                if "--remote-debugging-port=0" not in cmd or not re.fullmatch(
                    r"http://127\.0\.0\.1:\d+", cmd[-1]
                ):
                    continue
                for arg in cmd:
                    if arg.startswith("--user-data-dir="):
                        path = subprocess.check_output(["wslpath", "-u", arg.split("=", 1)[1]], text=True)
                        port = (Path(path.strip()) / "DevToolsActivePort").read_text().splitlines()
                        if port and port[0].isdigit():
                            urls = {cmd[-1]}
                            if paired:
                                for file in Path("harness/reports/local").glob("go2-live-*/session.json"):
                                    info = json.loads(file.read_text())
                                    if info.get("pid") == int(parent.name) and info.get("real_url") == cmd[-1]:
                                        urls.add(info.get("simulation_url"))
                                        break
                            return f"http://127.0.0.1:{port[0]}", urls
        except (OSError, ValueError):
            continue
    return None


def main():
    deadline = time.monotonic() + 240
    while time.monotonic() < deadline:
        session = edge_session()
        if session:
            endpoint, urls = session
            with sync_playwright() as playwright:
                browser = playwright.chromium.connect_over_cdp(endpoint, timeout=5000)
                for context in browser.contexts:
                    for page in context.pages:
                        if page.url.rstrip("/") in urls:
                            if len(urls) == 1 and page.locator('#device').input_value() == 'go2-real':
                                page.bring_to_front()
                                print('Simulation session open. Select Go2 simulation to view RViz.')
                                return
                            page.wait_for_function("""() =>
                                document.querySelector('#identity')?.textContent === '管理员' &&
                                ((document.querySelector('#screen-links')?.textContent === '2 / 2' &&
                                  document.querySelector('#rviz-live-image')?.naturalWidth > 0) ||
                                 (document.querySelector('#screen-links')?.textContent === '1 / 1' &&
                                  document.querySelector('#go2-camera-image')?.naturalWidth > 0))
                            """, timeout=60000)
                            page.bring_to_front()
                            print(f"Dashboard ready: {page.url}")
                            return
        time.sleep(1)
    raise SystemExit("Existing Dashboard did not become ready. Check the original console.")


if __name__ == "__main__":
    try:
        main()
    except Error as error:
        raise SystemExit(f"Dashboard unavailable: {error}") from None
