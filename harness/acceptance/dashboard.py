"""Exercise the actual dashboard in Chromium against all three live nodes."""

import os
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def browser_workflow(url, operator, admin, certificate, restart, image):
    runtime = Path(__file__).resolve().parents[2] / ".run/browser-runtime"
    env = dict(os.environ)
    libs = runtime / "usr/lib/x86_64-linux-gnu"
    if libs.is_dir():
        env["LD_LIBRARY_PATH"] = ":".join(filter(None, (str(libs), env.get("LD_LIBRARY_PATH"))))
    fonts = runtime / "usr/share/fonts"
    if fonts.is_dir():
        config = runtime / "fonts.conf"
        config.write_text(f'<fontconfig><include>/etc/fonts/fonts.conf</include><dir>{fonts}</dir></fontconfig>')
        env["FONTCONFIG_FILE"] = str(config)
    with sync_playwright() as runner:
        browser = runner.chromium.launch(headless=True, env=env, args=["--no-proxy-server"])
        page = browser.new_page(viewport={"width": 1450, "height": 1040})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        try:
            return exercise(page, url, operator, admin, certificate, restart, image, errors)
        except Exception as error:
            description = str(error).replace(operator, "[operator]").replace(admin, "[admin]")
            raise RuntimeError(f"browser acceptance failed: {description}") from None
        finally:
            browser.close()


def exchange(page, path, button):
    with page.expect_response(lambda response: response.url.endswith(path) and response.request.method == "POST") as pending:
        button.click()
    response = pending.value
    if not response.ok:
        raise RuntimeError(f"web action {path} returned {response.status}: {response.json().get('detail')}")
    return response.json()


def exercise(page, url, operator, admin, certificate, restart, image, errors):
    page.goto(url)

    def login(secret, role):
        field = page.get_by_label("访问令牌")
        expect(field).to_be_visible()
        field.evaluate("(element, secret) => {element.value = secret;}", secret)
        page.get_by_role("button", name="登录").click()
        expect(page.locator("#identity")).to_have_text(role)

    def refresh():
        page.get_by_role("button", name="刷新", exact=True).click()

    def status(text):
        expect(page.locator("#device-state")).to_contain_text(text, timeout=18000)

    login(operator, "操作员")
    expect(page.get_by_role("button", name="注册设备")).to_be_hidden()
    assert page.request.post(url + "/api/devices", headers={"Authorization": f"Bearer {operator}"},
                             data={"id": "denied-device", "label": "Blocked"}).status == 403
    page.get_by_role("button", name="退出", exact=True).click()
    login(admin, "管理员")
    expect(page.locator("#cloud-link")).to_have_text("TLSv1.3 · 双向认证")
    expect(page.locator("#robot-link")).to_have_text("TLSv1.3 · 双向认证", timeout=24000)
    status("在线")
    status("12")

    page.get_by_label("设备 ID", exact=True).fill("spare-sim")
    page.get_by_label("设备名称", exact=True).fill("待部署设备")
    registered = exchange(page, "/api/devices", page.get_by_role("button", name="注册设备"))
    assert registered["id"] == "spare-sim"
    expect(page.locator("#device option[value=spare-sim]")).to_have_count(1)
    page.get_by_label("选择设备").select_option("spare-sim")
    status("离线")
    page.get_by_label("选择设备").select_option("go2-sim")
    path = "/api/devices/go2-sim/enabled"
    assert exchange(page, path, page.get_by_role("button", name="禁用设备"))["enabled"] is False
    status("已禁用")
    expect(page.locator("#robot-link")).to_have_text("未建立")
    assert exchange(page, path, page.get_by_role("button", name="启用设备"))["enabled"] is True
    status("在线")
    print("PASS browser registration, operator authorization, disable and reconnect through RK3588", flush=True)

    first = exchange(page, "/api/policies", page.get_by_role("button", name="保存草稿"))["version"]
    title = page.get_by_role("button", name=f"下发 v{first}", exact=True)
    assert exchange(page, f"/api/policies/{first}/apply", title)["version"] == first
    expect(page.locator("#active-version")).to_have_text(str(first))
    page.get_by_label("平移上限（m/s）").fill(".10")
    second = exchange(page, "/api/policies", page.get_by_role("button", name="保存草稿"))["version"]
    assert exchange(page, f"/api/policies/{second}/apply", page.get_by_role("button", name=f"下发 v{second}", exact=True))["version"] == second
    expect(page.locator("#active-version")).to_have_text(str(second))
    rejected = exchange(page, "/devices/go2-sim/commands", page.get_by_role("button", name="前进", exact=True))
    assert rejected["error"] == "denied"
    expect(page.locator("#event-list")).to_contain_text("策略拒绝")
    new = exchange(page, f"/api/policies/{first}/rollback", page.get_by_role("button", name=f"回滚至 v{first} 内容"))["version"]
    assert new > second
    expect(page.locator("#active-version")).to_have_text(str(new))

    command_url = "/devices/go2-sim/commands"
    def command(label):
        result = exchange(page, command_url, page.get_by_role("button", name=label, exact=True))
        assert result["ok"], result
        return result

    stand = command("站立")
    initial = command("查询状态")
    move = command("前进")
    stopped = command("停止")
    delta = stopped["state"]["position_m"]["x"] - initial["state"]["position_m"]["x"]
    assert delta > .12, delta
    expect(page.locator("#event-list")).to_contain_text(move["request_id"])
    page.screenshot(path=str(image), full_page=True, animations="disabled")
    print(f"PASS browser policy apply/deny/rollback confirmed by RK3588; Go2 delta_x={delta:.3f} m", flush=True)

    page.get_by_label("新增公钥证书（PEM）").fill(Path(certificate).read_text())
    base = "/api/devices/go2-sim/certificates"
    cert = exchange(page, base, page.get_by_role("button", name="提交待激活证书"))["fingerprint"]
    exchange(page, f"{base}/{cert}/activate", page.get_by_role("button", name="激活证书", exact=True))
    expect(page.locator("#robot-link")).to_have_text("未建立")
    restart()
    expect(page.locator("#robot-link")).to_have_text("TLSv1.3 · 双向认证", timeout=24000)
    status("在线")
    status("12")
    wait = command("查询状态")
    exchange(page, f"{base}/{cert}/revoke", page.get_by_role("button", name="撤销证书"))
    expect(page.locator("#robot-link")).to_have_text("未建立")
    status("已禁用")
    expect(page.locator("#event-list")).to_contain_text("证书撤销")
    assert not errors, errors
    print("PASS certificate staging, hardware reconnect with rotated identity, revoke and audit view", flush=True)
    return [item["request_id"] for item in (stand, initial, move, stopped, wait)]
