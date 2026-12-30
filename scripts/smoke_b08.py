"""B08 浏览器联调。仅可在本地独立的演示库运行，会写入订单、分享和工单。"""

import os
from base64 import b64decode
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from smoke_b01 import BASE, check_layout
from smoke_b05 import API

IMAGE = b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGOUbE1lwAaYsIoO"
    "WgkAzw4BEwt8M8gAAAAASUVORK5CYII="
)


def capture(locator, name):
    if target := os.getenv("B08_CAPTURE_DIR"):
        # Only capture cleared links or the public DOM, never the address bar.
        locator.screenshot(path=Path(target) / (name + ".png"))


def run(page, guest):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    page.goto(BASE + "/passenger")
    button("乘客").click()
    button("登录").click()
    button("获取正式报价").click()
    with page.expect_response(API + "/orders") as created:
        button("立即叫车").click()
    order = created.value.json()["data"]
    expect(page.get_by_role("heading", name="等待接单")).to_be_visible()
    page.get_by_text("分享行程", exact=True).click()
    url = API + "/orders/" + order["id"] + "/shares"
    keys = []

    def lose_response(route):
        if route.request.method == "POST":
            keys.append(route.request.headers["idempotency-key"])
            if len(keys) == 1:
                assert route.fetch().status == 201
                return route.abort()
        route.continue_()

    page.route(url, lose_response)
    button("生成分享链接").click()
    button("重试原分享请求").click()
    link = page.get_by_label("行程分享链接")
    expect(link).to_be_visible()
    assert len(keys) == 2 and keys[0] == keys[1]
    check_layout(page)
    guest.add_init_script(
        "sessionStorage.setItem('tongtu.session', 'unrelated-session')"
    )
    with guest.expect_request("**/api/v1/shares/*") as read:
        guest.goto(link.input_value())
    assert "authorization" not in read.value.headers
    expect(guest.get_by_text("等待接单", exact=True)).to_be_visible()
    expect(guest.get_by_role("navigation")).to_have_count(0)
    assert order["order_no"] not in guest.locator("body").inner_text()
    check_layout(guest)
    capture(guest.locator(".auth-card"), "public")
    page.reload()
    page.get_by_text("分享行程", exact=True).click()
    expect(link).to_have_count(0)
    expect(button("撤销分享")).to_have_count(1)
    capture(page.locator("details").filter(has_text="分享行程"), "manage")
    button("撤销分享").click()
    expect(page.get_by_text("链接已撤销。")).to_be_visible()
    guest.get_by_role("button", name="刷新行程").click()
    expect(guest.get_by_text("链接无效、已撤销或已过期。")).to_be_visible()
    expect(guest.get_by_text("等待接单", exact=True)).to_have_count(0)

    page.get_by_role("link", name="投诉与工单").click()
    expect(button("提交工单")).to_be_disabled()
    page.get_by_label("问题描述").fill("希望核对本次叫车的等待时间。")
    page.locator("input[type=file]").set_input_files(
        {"name": "evidence.png", "mimeType": "image/png", "buffer": IMAGE}
    )
    expect(button("提交工单")).to_be_enabled()
    button("提交工单").evaluate("b => { b.click(); b.click() }")
    expect(page.get_by_text("工单已提交。")).to_be_visible()
    expect(page.locator("summary")).to_have_count(1)
    page.locator("summary").click()
    with page.expect_download() as file:
        button("下载证据图片").click()
    assert file.value.path().read_bytes().startswith(b"\x89PNG")
    page.get_by_label("补充说明").fill("已补充截图，请协助核实。")
    button("提交补充").click()
    expect(page.get_by_text("已补充工单。")).to_be_visible()
    page.get_by_label("工单状态").select_option("OPEN")
    page.locator("summary").click()
    expect(page.get_by_text("已补充截图，请协助核实。", exact=True)).to_be_visible()
    check_layout(page)
    page.set_viewport_size({"width": 1200, "height": 950})
    capture(page.locator(".columns"), "tickets")
    page.get_by_role("link", name="我的全部工单").click()
    expect(page.locator("summary")).to_have_count(1)
    page.get_by_role("link", name="返回历史行程").click()
    expect(button("导出 CSV")).to_be_enabled()
    page.get_by_label("用车类型").select_option("IMMEDIATE")
    expect(button("导出 CSV")).to_be_disabled()
    button("筛选").click()
    expect(button("导出 CSV")).to_be_enabled()
    capture(page.locator(".exports"), "export")
    check_layout(page)
    for fmt in ("CSV", "PDF"):
        with page.expect_download() as exported:
            button("导出 " + fmt).click()
        blob = exported.value.path().read_bytes()
        assert exported.value.suggested_filename == "my-trips." + fmt.lower()
        if fmt == "CSV":
            assert order["order_no"] in blob.decode("utf-8-sig")
        else:
            assert blob.startswith(b"%PDF-")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        executable = os.getenv("BROWSER_EXECUTABLE")
        browser = playwright.chromium.launch(
            executable_path=executable,
            channel=None if executable else os.getenv("BROWSER_CHANNEL", "msedge"),
            headless=True,
        )
        pages = [browser.new_page(timezone_id="America/Los_Angeles") for _ in range(2)]
        expect.set_options(timeout=15000)
        errors = []
        for session in pages:
            session.set_default_timeout(15000)
            session.on("pageerror", lambda error: errors.append(str(error)))
        run(*pages)
        assert not errors, errors
        browser.close()
        print(
            "B08 share recovery, revocation, ticket evidence and filtered exports passed"
        )
