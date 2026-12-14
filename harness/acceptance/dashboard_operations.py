"""Local browser evidence with an offline admin instance and labelled map fixture."""
import base64
import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

from deployment.offline_onboard import offline_onboard

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "harness/reports/console"


def render(page, width, height):
    page.set_viewport_size(dict(width=width, height=height))
    page.evaluate("scrollTo(0,0)")

    def capture(name):
        page.screenshot(path=OUTPUT / f"{name}-{width}.png", animations="disabled")

    def check_columns():
        columns = page.locator("#behavior .component-column")
        expect(columns).to_have_count(3)
        boxes = columns.evaluate_all("""cols => cols.map(c => {
          const box = c.getBoundingClientRect();
          return [box.top, box.bottom, c.scrollWidth - c.clientWidth];
        })""")
        assert len({(top, bottom) for top, bottom, _ in boxes}) == 1, boxes
        assert all(overflow <= 1 for _, _, overflow in boxes), boxes

    expect(page.locator("#workspace > #topology + #ota-validation")).to_be_visible()
    expect(page.locator("#behavior-title span")).to_have_text("智能体与本体行为安全")
    tags = page.locator("#workspace .domain-title:visible > span")
    expect(tags).to_have_count(4)
    backgrounds = tags.evaluate_all("tags => tags.map(tag => getComputedStyle(tag).backgroundColor)")
    assert len(set(backgrounds)) == 1 and backgrounds[0] != "rgba(0, 0, 0, 0)"
    check_columns()

    def check_copy(selector):
        visible_text = page.locator(selector).inner_text()
        for term in ("未闭环", "待接入", "待实现", "DEMO-WP", "DEMO_PROXY", "验收"):
            assert term not in visible_text, term

    check_copy("body")
    capture("after")
    for mode in ("ota", "geo", "crypto", "behavior"):
        if mode == "behavior":
            page.click(".domain-nav [data-domain=behavior]")
            expect(page.locator("#behavior-title")).to_be_in_viewport()
            page.locator("#behavior").screenshot(path=OUTPUT / f"behavior-card-{width}.png")
        page.click("#expand-" + mode)
        expect(page.locator("dialog")).to_be_visible()
        assert page.evaluate("document.querySelector('dialog').scrollWidth <= innerWidth")
        if mode == "ota":
            page.click('[data-scene="0"]')
            expect(page.locator("#op-result")).to_contain_text("未参与")
            page.click('[data-scene="2"]')
            expect(page.locator("#op-result")).to_contain_text("未执行实际OTA升级")
            page.click("#op-now")
            expect(page.locator("#ota-validation .op-values")).to_contain_text("—")
            page.click("#op-history")
            page.click('[data-scene="1"]')
        if mode == "geo":
            png = page.evaluate("""() => {
                const c=document.createElement("canvas");
                c.width=1200;c.height=650;
                const g=c.getContext("2d");
                g.fillStyle="#193550";g.fillRect(0,0,1200,650);
                g.fillStyle="#54728b";
                for(let x=90;x<1150;x+=230)for(let y=115;y<600;y+=290)g.fillRect(x,y,100,160);
                g.font="26px sans-serif";g.fillStyle="white";
                g.fillText("测试地图 · 仓储区域",42,60);
                return c.toDataURL().split(",")[1];
            }""")
            page.set_input_files("#map-file", dict(name="test-grid.png",mimeType="image/png",buffer=base64.b64decode(png)))
            page.fill("#res", "0.05")
            page.click("#clear-map")
            canvas = page.locator("#op-map")
            box = canvas.bounding_box()
            for x,y in ((.22,.13),(.58,.13),(.62,.55),(.38,.64),(.22,.46)):
                canvas.click(position=dict(x=x*box["width"],y=y*box["height"]))
            page.click("#save-map")
            expect(page.locator("#map-note")).to_contain_text("已保存")
            page.locator("dialog").evaluate("el=>el.scrollTop=0")
        if mode == "crypto":
            for i in (0,2,3,1):
                page.select_option("#example",index=i)
                page.click("#encrypt-example")
                expect(page.locator("#encrypt-example")).to_be_enabled()
                expect(page.locator("#samples")).to_contain_text("完整性通过")
            expect(page.locator("#samples img")).to_have_count(2)
        if mode == "behavior":
            check_columns()
            expect(page.locator("dialog #behavior-feedback")).to_be_visible()
            expect(page.locator("dialog #device")).to_have_value("go2-real")
            expect(page.locator("dialog [data-command=move]")).to_be_disabled()
        check_copy("dialog")
        capture(mode)
        if mode == "behavior":
            page.click("#expand-behavior")
            expect(page.locator("#workspace > #behavior")).to_be_visible()
            check_columns()
        else:
            page.keyboard.press("Escape")
        expect(page.locator("dialog")).to_be_hidden()


def main():
    os.environ["EFW_RK_HOST"]="127.0.0.1"
    runtime=ROOT/".run/browser-runtime"
    env=dict(os.environ, LD_LIBRARY_PATH=str(runtime/"usr/lib/x86_64-linux-gnu"))
    if (runtime/"fonts.conf").exists():
        env["FONTCONFIG_FILE"]=str(runtime/"fonts.conf")
    OUTPUT.mkdir(parents=True,exist_ok=True)
    with offline_onboard() as (url,token),sync_playwright() as pw:
        browser=pw.chromium.launch(env=env)
        for size in [(1920,1080),(1440,900)]:
            page=browser.new_page()
            page.set_default_timeout(5000)
            errors=[]
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.goto(url)
            page.fill("#token",token)
            page.click("#login button")
            expect(page.locator("#ota-archive-rows tr")).to_have_count(3)
            render(page,*size)
            assert not errors,errors
            page.close()
            print("PASS",size)
        browser.close()


if __name__=="__main__":
    main()
