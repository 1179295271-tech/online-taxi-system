"""Run with the local demo running and Playwright installed."""

import os
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    browser = p.chromium.launch(
        channel=os.getenv("BROWSER_CHANNEL", "msedge"), headless=True
    )
    page = browser.new_page(viewport={"width": 1390, "height": 880})
    page.set_default_timeout(15000)
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("console", lambda m: print(m.text[:200]) if m.type == "error" else None)
    page.goto("http://127.0.0.1:5173")
    button = lambda name: page.get_by_role("button", name=name, exact=True)
    button("乘客").wait_for()
    # Login remains a centered single column across desktop and phone sizes.
    for width, height in [(1440, 900), (1366, 768), (390, 844), (375, 667)]:
        page.set_viewport_size({"width": width, "height": height})
        card = page.locator(".login-card").bounding_box()
        assert card is not None
        assert abs(card["x"] + card["width"] / 2 - width / 2) < 2
        assert page.evaluate(
            "document.documentElement.scrollWidth <= innerWidth && "
            "document.documentElement.scrollHeight <= innerHeight + 1"
        ), f"Login overflow at {width}x{height}"
        assert page.locator("#phone").is_visible()
        assert page.locator("#password").is_visible()
    page.set_viewport_size({"width": 1390, "height": 880})

    for role, title in [
        ("乘客", "路线预览"),
        ("司机", "我的车辆"),
        ("管理员", "运营概览"),
    ]:
        button(role).click()
        button("登录").click()
        page.get_by_text(title, exact=True).wait_for()
        if role == "乘客":
            page.set_viewport_size({"width": 390, "height": 844})
            button("查看预估").click()
            page.get_by_text("¥8.00", exact=False).wait_for()

            page.get_by_text("我的订单", exact=True).click()
            page.get_by_text("暂无行程记录").wait_for()
        page.reload()
        page.get_by_text("个人资料", exact=True).click()
        page.get_by_text("实名状态", exact=False).wait_for()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
        button("退出登录").click()
        button("登录").wait_for()
        print(role, "ok")
    assert not errors, errors
    browser.close()
