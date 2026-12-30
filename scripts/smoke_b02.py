"""B02 browser acceptance against a disposable local demo database."""

import os
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:5173"


def run(page):
    expect.set_options(timeout=15_000)

    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def link(name):
        return page.get_by_role("link", name=name, exact=True)

    page.goto(BASE + "/passenger/contacts")
    button("乘客").click()
    button("登录").click()
    link("管理紧急联系人").click()
    expect(page.get_by_role("heading", name="紧急联系人", exact=True)).to_be_visible()
    for width in (320, 390, 820, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
            width
        )
    page.set_viewport_size({"width": 390, "height": 844})
    name = "B02验收-" + uuid4().hex[:8]
    page.get_by_label("姓名", exact=True).fill(name)
    page.get_by_label("手机号", exact=True).fill("123")
    button("保存联系人").click()
    expect(page.get_by_text("请输入 11 位有效手机号")).to_be_visible()
    page.get_by_label("手机号", exact=True).fill("13800000001")
    # Simulate a failed request; the form must keep the input and support retry.
    page.route(
        "**/api/v1/me/contacts",
        lambda route: (
            route.fulfill(status=503, json={"error": {"message": "测试网络错误"}})
            if route.request.method == "POST"
            else route.continue_()
        ),
        times=1,
    )
    button("保存联系人").click()
    expect(page.get_by_text("保存未确认", exact=False)).to_be_visible()
    expect(page.get_by_label("姓名", exact=True)).to_have_value(name)
    expect(page.get_by_label("手机号", exact=True)).to_have_value("13800000001")
    button("保存联系人").click()
    row = page.get_by_role("listitem").filter(has_text=name)
    expect(row).to_have_count(1)
    expect(row).to_contain_text("13800000001")
    page.reload()
    expect(row).to_have_count(1)
    row.get_by_role("button", name="编辑").click()
    page.get_by_label("手机号", exact=True).fill("13900000002")
    button("保存联系人").click()
    expect(row).to_contain_text("13900000002")
    row.get_by_role("button", name="删除").click()
    dialog = page.get_by_role("dialog", name="删除联系人")
    expect(dialog).to_be_visible()
    # Verify the actual computed layout, not merely existence in the DOM.
    for width in (320, 390, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        result = dialog.evaluate("""async el => {
          await Promise.all(el.getAnimations({subtree: true}).map(a => a.finished.catch(() => {})));
          const box = el.querySelector('.el-message-box').getBoundingClientRect();
          const overlay = el;
          const button = el.querySelector('.el-button--danger');
          return {
            centeredX: Math.abs(box.left + box.width / 2 - innerWidth / 2) < 3,
            centeredY: Math.abs(box.top + box.height / 2 - innerHeight / 2) < 5,
            fits: box.left >= 0 && box.right <= innerWidth && box.top >= 0 && box.bottom <= innerHeight,
            fixed: overlay && getComputedStyle(overlay).position === 'fixed',
            destructive: button && getComputedStyle(button).backgroundColor !== 'rgba(0, 0, 0, 0)'
          };
        }""")
        assert all(result.values()), (width, result)
    page.set_viewport_size({"width": 390, "height": 844})
    button("取消").click()
    expect(dialog).to_be_hidden()
    expect(row).to_have_count(1)
    row.get_by_role("button", name="删除").click()
    page.get_by_role("dialog").get_by_role("button", name="删除", exact=True).click()
    expect(row).to_have_count(0)
    link("维护个人资料").click()
    expect(page.get_by_role("heading", name="个人资料")).to_be_visible()
    expect(page.get_by_role("button", name="修改昵称")).to_be_visible()
    expect(page.get_by_text("实名认证", exact=True)).to_be_visible()
    expect(button("去认证")).to_be_visible()
    button("退出登录").click()
    for role, route in [("司机", "/driver"), ("管理员", "/admin")]:
        button(role).click()
        button("登录").click()
        expect(page).to_have_url(BASE + route)
        page.goto(BASE + "/passenger/contacts")
        expect(page).to_have_url(BASE + route)
        button("退出登录").click()
    print("B02 browser acceptance passed")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        executable = os.getenv("BROWSER_EXECUTABLE")
        browser = playwright.chromium.launch(
            executable_path=executable,
            channel=None if executable else os.getenv("BROWSER_CHANNEL", "msedge"),
            headless=True,
        )
        page = browser.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        run(page)
        assert not errors, errors
        browser.close()
