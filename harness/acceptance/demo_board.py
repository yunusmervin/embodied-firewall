"""Isolated real RK3588 checks. Never configure a Jetson or issue a behavior command."""
import json
import os
import tempfile
import time
from pathlib import Path

from playwright.sync_api import expect,sync_playwright

from cloud.backend.demo_service import Demo
from deployment.ota_demo import open_panel, serve
from harness.acceptance.dashboard_selection import ROOT


def wait_for(check, timeout=15):
    end=time.monotonic()+timeout
    while time.monotonic()<end:
        if check():
            return
        time.sleep(.2)
    raise TimeoutError("expected service state unavailable")


def exercise(demo, url, admin, images):
    wait_for(lambda: demo.state()["guard_online"])
    assert demo.nodes.jetson is None and not demo.state()["health"]["probe_enabled"]
    print("RK isolated",demo.state()["endpoint"],"no upstream")
    env=os.environ.copy()
    runtime=ROOT/".run/browser-runtime"
    env["LD_LIBRARY_PATH"]=str(runtime/"usr/lib/x86_64-linux-gnu")+":"+env.get("LD_LIBRARY_PATH","")
    if (runtime/"fonts.conf").exists():
        env["FONTCONFIG_FILE"]=str(runtime/"fonts.conf")
    with sync_playwright() as runner:
        browser=runner.chromium.launch(env=env)
        page=browser.new_page(viewport=dict(width=1600,height=900))
        errors=[]
        page.on("pageerror",lambda exc:errors.append(str(exc)))
        open_panel(page,url,admin)
        page.click("#ota-policy")
        for action in ["save","publish","deploy"]:
            with page.expect_response(lambda r:r.url.endswith("/api/demo/policy")) as resp:
                page.click("#ota-"+action,timeout=8000)
            assert resp.value.ok,resp.value.status
            print(action,resp.value.json()["status"])
        expect(page.locator("#ota-active")).to_contain_text("v1")
        phases=[s for s, in demo.db.execute("SELECT status FROM transitions ORDER BY rowid")]
        assert phases==["draft","published","sent","received","active"],phases
        print("transitions",phases)
        page.click("#ota-demo")
        expect(page.locator("#ota-isolated")).to_be_visible()
        for kind,result in [("anonymous","denied"),("unauthorized","denied"),("authorized","allowed")]:
            with page.expect_response(lambda r:r.url.endswith("/api/demo/check")) as resp:
                page.click('[data-check="'+kind+'"]',timeout=8000)
            event=resp.value.json()
            assert event["result"]==result and event["forwarded"] is False
            expect(page.locator("#ota-log")).to_contain_text(event["request_id"])
            print(kind,result,event["reason"],event["request_id"],event["latency_ms"])
        metrics=demo.hub.snapshot(demo.run)["metrics"]
        print("metrics",json.dumps(metrics))
        assert metrics["illegal_forwarded"]==0 and metrics["blocked"]==2 and metrics["block_rate"]==1
        assert demo.state()["health"]["forwarded_total"]==0
        expect(page.locator("#ota-feed")).to_contain_text("已连接")
        page.wait_for_timeout(500)
        page.screenshot(path=images/"demo-proxy.png",full_page=True)
        page.click("#ota-policy")
        page.screenshot(path=images/"demo-policy.png",full_page=True)
        assert not errors,errors
        browser.close()
    old=demo.nodes.children["guard"]
    old.stdin.close()
    wait_for(lambda:demo.nodes.children["guard"] is not old and demo.state()["guard_online"])
    assert demo.state()["policy"] is None
    assert demo.check("authorized")["reason"]=="no_policy"
    demo.change("deploy",demo.state()["policies"][0]["policy"])
    assert demo.state()["policy"]["policy_version"]==1
    print("T11 isolated restart denied before explicit redeploy; restored v1")


def main():
    images=ROOT/"harness/reports/demo"
    images.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as d:
        demo=Demo(d,os.getenv("EFW_RK_HOST","192.168.0.49"))
        with serve(demo) as (url,admin):
            exercise(demo,url,admin,images)


if __name__=="__main__":
    main()
