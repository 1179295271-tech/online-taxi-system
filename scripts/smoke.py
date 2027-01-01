"""Run with the local demo running and Playwright installed."""

import os
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(
        executable_path=os.getenv("BROWSER_EXECUTABLE"),
        channel=None if os.getenv("BROWSER_EXECUTABLE") else os.getenv("BROWSER_CHANNEL", "msedge"), headless=True
    )
    page = browser.new_page(viewport={"width": 1390, "height": 880})
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: print(m.text[:200]) if m.type == "error" else None)
    page.goto("http://127.0.0.1:5173")
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    button("乘客").wait_for()
    for width, height in [(1440, 900), (1366, 768), (390, 844), (375, 667)]:
        page.set_viewport_size({"width": width, "height": height})
        card = page.locator(".auth-card").bounding_box()
        assert card and abs(card["x"] + card["width"] / 2 - width / 2) < 2
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert page.get_by_label("手机号码", exact=True).is_visible()
        assert page.get_by_label("密码", exact=True).is_visible()
    page.set_viewport_size({"width": 1390, "height": 880})

    for route in ("注册", "登录"):
        page.get_by_role("link", name=route, exact=True).click()
        page.wait_for_url("**/register" if route == "注册" else "**/login")
        page.set_viewport_size({"width": 360, "height": 740})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.set_viewport_size({"width": 1390, "height": 880})
        password = page.get_by_label("密码", exact=True)
        assert password.get_attribute("type") == "password"
        password.fill("VisibleTest123")
        button("显示密码").click()
        assert password.get_attribute("type") == "text"
        button("隐藏密码").click()
        assert password.get_attribute("type") == "password"
        assert password.input_value() == "VisibleTest123"

    page.get_by_role("link", name="注册", exact=True).click()
    phone = page.get_by_label("手机号码", exact=True)
    phone.fill("19900000001")
    button("获取验证码").click()
    page.locator("#phone-error").get_by_text("该手机号已注册，请登录", exact=False).wait_for()
    assert button("注册").is_disabled()
    phone.fill("19900000002")
    assert not page.locator("#phone-error").is_visible()
    assert button("获取验证码").is_enabled()
    page.get_by_role("link", name="登录", exact=True).click()

    for role, title in [
        ("乘客", "行程报价"),
        ("司机", "我的车辆"),
        ("管理员", "运营概览"),
    ]:
        button(role).click()
        button("登录").click()
        page.get_by_text(title, exact=True).wait_for()
        if role == "乘客":
            page.set_viewport_size({"width": 390, "height": 844})
            button("获取正式报价").click()
            page.get_by_text("¥8.00", exact=True).wait_for()

            page.get_by_text("我的订单", exact=True).click()
            page.get_by_text("暂无行程记录").wait_for()
        page.reload()
        page.get_by_text("个人资料", exact=True).click()
        page.get_by_text("昵称", exact=True).wait_for()
        if role in ("司机","乘客"):
            page.get_by_text("实名认证", exact=True).wait_for()
        else:
            assert page.get_by_text("实名认证", exact=True).count() == 0
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        button("退出登录").click()
        button("登录").wait_for()
        print(role, "ok")
    assert not errors, errors
    browser.close()
