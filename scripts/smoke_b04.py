"""B04 浏览器联调。仅针对已启动的独立演示库，会留下已取消订单。"""

import os
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from smoke_b01 import BASE, ORDERS, check_layout

CREATE = "**/api/v1/orders"


def run(page):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def status(name):
        return page.get_by_role("heading", name=name, exact=True)

    def twice(locator):
        locator.evaluate("el => {el.click(); el.click()}")

    # B09 已接入推送。本用例主动断开订单通道，单独验证 3 秒授权轮询。
    page.add_init_script("window.WebSocket = undefined")
    page.goto(BASE + "/passenger")
    button("乘客").click()
    button("登录").click()
    button("获取正式报价").click()
    expect(button("立即叫车")).to_be_enabled()

    writes = []
    page.on(
        "request",
        lambda r: writes.append(r) if r.url == BASE + "/api/v1/orders" else None,
    )
    # 报价失效，下一次报价仍来自 D02，即使同价也要重新确认。
    page.route(
        CREATE,
        lambda route: route.fulfill(
            status=409,
            json={
                "error": {
                    "code": "QUOTE_CHANGED",
                    "details": {"replacement_quote": None},
                }
            },
        ),
        times=1,
    )
    button("立即叫车").click()
    expect(page.get_by_text("报价已变化", exact=False)).to_be_visible()
    expect(button("立即叫车")).to_be_enabled()

    # 服务端已经创建，浏览器收不到响应。刷新后必须重放同一个命令。
    created = []

    def lose_response(route):
        result = route.fetch()
        assert result.status == 201, result.text()
        created.append((route.request, result.json()["data"]))
        route.abort()

    page.route(CREATE, lose_response, times=1)
    twice(button("立即叫车"))
    expect(button("重试原请求")).to_be_visible()
    page.reload()
    with page.expect_response(CREATE) as replay:
        button("重试原请求").click()
    assert len(writes) == 3 and len(created) == 1
    original, order = created[0]
    assert original.post_data_json["quote_id"] != writes[0].post_data_json["quote_id"]
    sent = replay.value.request
    assert sent.headers["idempotency-key"] == original.headers["idempotency-key"]
    assert (
        sent.post_data_json
        == original.post_data_json
        == {"type": "IMMEDIATE", "quote_id": order["quote_id"]}
    )
    assert replay.value.json()["data"]["id"] == order["id"]
    expect(status("等待接单")).to_be_visible()
    check_layout(page)
    detail = BASE + "/api/v1/orders/" + order["id"]
    with page.expect_request(detail, timeout=7000) as poll:
        pass
    assert poll.value.headers["authorization"].startswith("Bearer ")
    button("取消订单").click()
    page.get_by_label("取消原因").fill("   ")
    expect(button("确认取消")).to_be_disabled()
    page.get_by_label("取消原因").fill("计划改变")

    if os.getenv("B04_ONLINE_DRIVER") == "1":
        # 在取消请求发出后，先让已出车的测试司机接单。
        driver = page.request.post(
            BASE + "/api/v1/auth/login",
            data={"phone": "19900000002", "password": "RideDemo!26"},
        ).json()["data"]

        def accept_first(route):
            accepted = page.request.post(
                detail + "/accept",
                headers={
                    "Authorization": "Bearer " + driver["access_token"],
                    "Idempotency-Key": uuid4().hex,
                },
                data={"expected_version": order["version"]},
            )
            assert accepted.ok, accepted.text()
            route.continue_()

        page.route(detail + "/cancel", accept_first, times=1)
        with page.expect_response(detail + "/cancel") as conflict:
            button("确认取消").click()
        assert conflict.value.status == 409
        expect(status("司机已接单")).to_be_visible()
        expect(page.get_by_text("订单状态已变化", exact=False)).to_be_visible()
        expect(button("确认取消")).to_have_count(0)
        button("取消订单").click()
        expect(page.get_by_label("取消原因")).to_have_value("计划改变")
        check_layout(page)

    with page.expect_response(detail + "/cancel") as result:
        twice(button("确认取消"))
    assert result.value.ok, result.value.text()
    cancelled = result.value.json()["data"]
    assert cancelled["cancel_reason"] == "计划改变"
    assert (
        result.value.request.post_data_json["expected_version"]
        == cancelled["version"] - 1
    )
    expect(status("已取消")).to_be_visible()
    expect(button("取消订单")).to_have_count(0)
    check_layout(page)
    page.get_by_role("link", name="返回历史行程").click()
    day = (
        datetime.fromisoformat(order["created_at"])
        .astimezone(timezone(timedelta(hours=8)))
        .date()
    )
    page.get_by_label("订单状态").select_option("CANCELLED")
    page.get_by_label("开始日期").fill(str(day + timedelta(days=1)))
    page.get_by_label("结束日期").fill(str(day))
    expect(button("筛选")).to_be_disabled()
    page.get_by_label("开始日期").fill(str(day))
    with page.expect_request(ORDERS) as filtered:
        button("筛选").click()
    query = parse_qs(urlsplit(filtered.value.url).query)
    assert query["status"] == ["CANCELLED"] and query["page"] == ["1"]
    assert "from" in query and "to" in query
    page.get_by_text(order["order_no"], exact=False).first.click()
    expect(status("已取消")).to_be_visible()
    page.get_by_role("link", name="返回历史行程").click()
    expect(page.get_by_label("订单状态")).to_have_value("CANCELLED")
    expect(page.get_by_label("结束日期")).to_have_value(str(day))
    check_layout(page)
    button("重置").click()
    expect(page.get_by_label("开始日期")).to_have_value("")


if __name__ == "__main__":
    with sync_playwright() as playwright:
        executable = os.getenv("BROWSER_EXECUTABLE")
        browser = playwright.chromium.launch(
            executable_path=executable,
            channel=None if executable else os.getenv("BROWSER_CHANNEL", "msedge"),
            headless=True,
        )
        page = browser.new_page(timezone_id="America/Los_Angeles")
        page.set_default_timeout(12000)
        expect.set_options(timeout=12000)
        errors, writes = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda req: writes.append(req.url) if req.method == "POST" else None,
        )
        run(page)
        assert not errors, errors
        assert sum(url.endswith("/orders") for url in writes) == 3
        assert sum(url.endswith("/cancel") for url in writes) == (
            2 if os.getenv("B04_ONLINE_DRIVER") == "1" else 1
        )
        browser.close()
        print("B04 passenger smoke passed")
