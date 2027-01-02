"""B05 浏览器联调。只在本地独立演示库运行，会产生已完成订单和测试渠道流水。"""

import json
import os
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from playwright.sync_api import expect, sync_playwright
from smoke_b01 import BASE, check_layout

API = BASE + "/api/v1"


def check_example(page):
    # AC-15 的优惠样例仅用于展示验收，不向后端发送这笔支付。
    case = (
        Path(__file__).resolve().parents[1]
        / "docs/api/d01/fixtures/order-completed.json"
    )
    result = json.loads(case.read_text(encoding="utf8"))
    order = result["data"]
    order.update(
        billing_status="FROZEN", simulated=True, observation_source="SIMULATED"
    )
    path = "/orders/" + order["id"]

    # 示例详情的重订阅不能回读演示库中的同号真实订单。
    def example(route):
        route.fulfill(json=result)

    page.route(API + path, example)
    page.goto(BASE + "/passenger" + path)
    bill = page.get_by_role("region", name="行程账单")
    expect(bill.get_by_text("预估费用 ¥24.60")).to_be_visible()
    expect(bill.get_by_text("¥27.60", exact=True)).to_be_visible()
    expect(bill.get_by_text("比预估多 ¥3.00")).to_be_visible()
    expect(bill.get_by_text("里程费增加 ¥1.80，时长费增加 ¥1.20")).to_be_visible()
    bill.get_by_text("查看费用明细").click()
    expect(bill.get_by_text("32 分")).to_be_visible()
    expect(bill.get_by_text("评价本次行程")).to_be_visible()
    expect(bill.get_by_role("button")).to_have_count(0)
    check_layout(page)
    page.unroute(API + path, example)


def run(page, *, dispatch=None):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    def status(name):
        expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()

    def data(response):
        assert response.ok, response.text()
        return response.json()["data"]

    page.goto(BASE + "/passenger")
    button("乘客").click()
    button("登录").click()
    button("获取正式报价").click()
    with page.expect_response(API + "/orders") as created:
        button("立即叫车").click()
    order = data(created.value)
    status("等待接单")
    path = "/orders/" + order["id"]
    auth = data(
        page.request.post(
            API + "/auth/login",
            data={"phone": "19900000002", "password": "RideDemo!26"},
        )
    )
    driver = {"Authorization": "Bearer " + auth["access_token"]}

    def get(url):
        return data(page.request.get(API + url, headers=driver))

    def post(url, **body):
        return data(
            page.request.post(
                API + url, data=body, headers={**driver, "Idempotency-Key": uuid4().hex}
            )
        )

    profile = get("/drivers/me")
    assert not profile["online"], "请使用已收车的独立演示司机"
    vehicle = next(
        v
        for v in profile["vehicles"]
        if v["vehicle_type_id"] == order["vehicle_type_id"]
    )
    post("/drivers/me/online", online=True, vehicle_id=vehicle["id"])
    acceptance = {"expected_version": order["version"]}
    if dispatch:
        acceptance = dispatch(page, order, get, post)
    order = post(path + "/accept", **acceptance)
    order = post(path + "/arrive", expected_version=order["version"])
    code = page.locator(".boarding-code")
    expect(code).to_be_visible()
    order = post(path + "/start", expected_version=order["version"], boarding_code=code.inner_text().strip())
    # C05 接收模拟位置，D04 计算实测距离和时间，并生成冻结账单。
    for longitude in (117.1, 117.10001):
        receipt = post(
            "/drivers/me/locations",
            longitude=longitude,
            latitude=39.1,
            coord_system="GCJ02",
            collected_at=datetime.now(UTC).isoformat(),
            source="SIMULATED",
        )
        assert receipt["status"] == "ACCEPTED"
        if longitude == 117.1:
            status("行程中")
            expect(page.get_by_role("region", name="行程账单")).to_have_count(0)
    order = post(path + "/end", expected_version=order["version"])
    assert order["billing_status"] == "FROZEN"
    post("/drivers/me/online", online=False)
    expect(page.get_by_role("dialog", name="已送达 · 待支付")).to_be_visible()
    expect(page.get_by_text("评价本次行程")).to_have_count(0)
    check_layout(page)

    # 第一次断网，双击只发一次。刷新后点原请求，校验同键和最小请求体。
    url = API + path + "/payments"
    writes = []
    page.on("request", lambda req: writes.append(req) if req.url == url else None)
    page.route(url, lambda route: route.abort(), times=1)
    pay = button("确认支付 ¥" + order["actual_fare"])
    expect(pay).to_be_enabled()
    pay.evaluate("el => {el.click(); el.click()}")
    expect(button("重试原支付请求")).to_be_enabled()
    page.reload()
    with page.expect_response(url) as retry:
        button("重试原支付请求").click()
    payment = data(retry.value)
    assert len(writes) == 2
    assert writes[0].headers["idempotency-key"] == writes[1].headers["idempotency-key"]
    assert all(r.post_data_json == {"channel": "TEST"} for r in writes)
    assert (
        payment["order_id"] == order["id"] and payment["amount"] == order["actual_fare"]
    )
    # A05 测试场景由可信服务选择，浏览器绝不传入渠道结果。
    if payment["status"] == "FAILED":
        expect(page.get_by_text("上次支付已失败", exact=False)).to_be_visible()
        with page.expect_response(url) as again:
            button("重新支付 ¥" + order["actual_fare"]).click()
        assert (
            writes[1].headers["idempotency-key"] != writes[2].headers["idempotency-key"]
        )
        payment = data(again.value)
    sent = len(writes)
    if payment["status"] == "UNKNOWN":
        expect(page.get_by_text("支付结果未知", exact=False)).to_be_visible()
        expect(page.get_by_text("评价本次行程")).to_have_count(0)
        page.reload()
        with page.expect_response(API + "/payments/" + payment["id"]) as query:
            button("查询支付结果").click()
        payment = data(query.value)
    assert payment["status"] == "SUCCEEDED" and len(writes) == sent
    dialog = page.get_by_role("dialog", name="支付成功 · 评价司机")
    expect(dialog).to_be_visible()
    expect(button("提交评价")).to_be_disabled()
    expect(page.get_by_role("radio")).to_have_count(5)
    check_layout(page)
    dialog.get_by_role("button", name="稍后评价").click()
    status("已完成")
    assert get(path)["payment_status"] == "SUCCEEDED"
    entries = get("/drivers/me/income")["entries"]["items"]
    paid = [row for row in entries if row["order_id"] == order["id"]]
    assert len(paid) == 1 and paid[0]["amount"] == payment["amount"]
    assert paid[0]["entry_type"] == "INCOME"
    check_example(page)
    return order["id"]


if __name__ == "__main__":
    with sync_playwright() as playwright:
        executable = os.getenv("BROWSER_EXECUTABLE")
        browser = playwright.chromium.launch(
            executable_path=executable,
            channel=None if executable else os.getenv("BROWSER_CHANNEL", "msedge"),
            headless=True,
        )
        page = browser.new_page(timezone_id="America/Los_Angeles")
        page.set_default_timeout(15000)
        expect.set_options(timeout=15000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        run(page)
        assert not errors, errors
        browser.close()
        print("B05 passenger bill, payment and C06 income smoke passed")
