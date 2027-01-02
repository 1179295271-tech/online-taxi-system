"""B07 乘客评价及司机查看。仅在本地独立、已初始化的演示库运行。"""

import os

from playwright.sync_api import expect, sync_playwright
from smoke_b01 import BASE, check_layout
from smoke_b05 import API
from smoke_b05 import run as complete_ride


def run(page, driver, *, dispatch=None):
    order_id = complete_ride(page, dispatch=dispatch)
    path = f"/orders/{order_id}"
    url = API + path + "/reviews"
    page.goto(BASE + "/passenger" + path)
    page.get_by_text("评价本次行程").click()

    driver.goto(BASE + "/driver")
    driver.get_by_role("button", name="司机", exact=True).click()
    driver.get_by_role("button", name="登录", exact=True).click()
    driver.get_by_role("link", name="我的评价").click()
    expect(driver.get_by_text("暂未收到评价。")).to_be_visible()
    check_layout(driver)

    submit = page.get_by_role("button", name="提交评价")
    expect(submit).to_be_disabled()
    page.get_by_role("radio", name="5 星").check()
    text = page.get_by_role("textbox", name="文字评价（选填）")
    text.fill("行" * 1001)
    expect(submit).to_be_disabled()
    content = "准时到达，行车平稳。<b>谢谢</b>"
    text.fill(content)
    expect(submit).to_be_enabled()
    check_layout(page)
    writes = []
    page.on("request", lambda req: writes.append(req) if req.url == url else None)
    page.route(url, lambda route: route.abort(), times=1)
    submit.evaluate("el => {el.click(); el.click()}")
    retry = page.get_by_role("button", name="重试原评价请求")
    expect(retry).to_be_enabled()
    expect(text).to_be_disabled()

    # 第二次写入已经提交，但模拟丢失成功响应，页面通过订单读取恢复。
    def drop_receipt(route):
        response = route.fetch()
        assert response.status == 201, response.text()
        route.abort()

    page.route(url, drop_receipt, times=1)
    retry.click()
    expect(page.get_by_text("已评价", exact=True)).to_be_visible()
    assert len(writes) == 2
    assert writes[0].headers["idempotency-key"] == writes[1].headers["idempotency-key"]
    assert all(r.post_data_json == {"score": 5, "content": content} for r in writes)
    page.reload()
    expect(page.get_by_text("已评价", exact=True)).to_be_visible()
    expect(page.get_by_text("评价本次行程")).to_have_count(0)
    assert len(writes) == 2
    check_layout(page)

    with driver.expect_response("**/drivers/me/reviews?*") as received:
        driver.get_by_role("button", name="刷新评价").click()
    result = received.value.json()["data"]
    assert result["total"] == 1 and result["average_score"] == "5.00"
    assert set(result["items"][0]) == {"review_id", "score", "content", "created_at"}
    expect(driver.get_by_text("5.0 / 5.0", exact=True)).to_be_visible()
    expect(driver.get_by_text(content, exact=True)).to_be_visible()
    driver.get_by_text("评分规则").click()
    expect(driver.get_by_text("规则版本 mean-v1")).to_be_visible()
    check_layout(driver)
    return order_id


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
        print("B05 payment, B07 review recovery and C06 driver review smoke passed")
