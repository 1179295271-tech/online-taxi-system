"""B01 乘客端浏览器验收。先在本机启动开发演示服务，使用独立的浏览器会话。"""

import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:5173"
ORDERS = "**/api/v1/orders?*"


def check_layout(page):
    for width in (320, 390, 820, 1280):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
            page.url,
            width,
        )
    page.set_viewport_size({"width": 390, "height": 844})


def run(page):
    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def link(label):
        return page.get_by_role("link", name=label, exact=True)

    # 模拟浏览器拒绝定位，测试不读取真实位置。
    page.add_init_script("""
      Object.defineProperty(navigator, 'geolocation', {
        value: { getCurrentPosition: (_, fail) => fail({code: 1}) }
      });
    """)
    page.goto(BASE + "/passenger/reservation")
    button("乘客").click()
    button("登录").click()
    expect(page.get_by_text("行程报价")).to_be_visible()
    check_layout(page)
    button("获取定位").click()
    expect(page.get_by_text("定位权限已拒绝", exact=False)).to_be_visible()
    button("选为起点：体育馆").click()
    button("选为终点：北门").click()
    expect(page.locator('select[aria-label="起点"] option:checked')).to_have_text(
        "体育馆"
    )
    expect(page.locator('select[aria-label="终点"] option:checked')).to_have_text(
        "北门"
    )
    button("交换地点").click()
    expect(page.locator('select[aria-label="起点"] option:checked')).to_have_text(
        "北门"
    )
    link("预约用车").click()
    button("获取正式报价").click()
    expect(page.get_by_text("请选择出发时间")).to_be_visible()
    departure = datetime.now(timezone(timedelta(hours=8))) + timedelta(hours=1)
    when = departure.strftime("%Y-%m-%dT%H:%M")
    page.locator("input[type=datetime-local]").fill(when)
    check_layout(page)
    page.route(
        "**/api/v1/quotes",
        lambda route: route.fulfill(
            status=503,
            json={
                "error": {
                    "code": "ROUTE_UNAVAILABLE",
                    "message": "暂无路线",
                    "details": {},
                    "trace_id": "b01",
                }
            },
        ),
        times=1,
    )
    button("获取正式报价").click()
    expect(page.get_by_text("暂无路线", exact=False)).to_be_visible()
    expect(page.locator("input[type=datetime-local]")).to_have_value(when)
    with page.expect_response("**/api/v1/quotes") as retry:
        button("重试报价").click()
    assert retry.value.request.post_data_json["departure_at"] == when + ":00+08:00"
    expect(button("预约叫车")).to_be_enabled()
    # 控制响应时机，确认加载中、错误、空列表三种显示互不混淆。
    pending = []
    page.route(ORDERS, lambda route: pending.append(route), times=1)
    with page.expect_request(ORDERS):
        link("我的订单").click()
    expect(page.get_by_text("正在加载行程…")).to_be_visible()
    pending[0].fulfill(
        status=503,
        json={
            "error": {
                "code": "DATABASE_UNAVAILABLE",
                "message": "暂不可用",
                "details": {},
                "trace_id": "b01",
            }
        },
    )
    expect(page.get_by_text("行程加载失败", exact=False)).to_be_visible()
    page.route(
        ORDERS,
        lambda route: route.fulfill(
            json={
                "data": {"items": [], "total": 0, "page": 1, "page_size": 20},
                "trace_id": "b01",
            }
        ),
        times=1,
    )
    button("重新加载").click()
    expect(page.get_by_text("暂无行程记录")).to_be_visible()
    check_layout(page)
    link("查看订单详情示例").click()
    expect(page.get_by_text("待结算")).to_be_visible()
    expect(page.get_by_text("津A·***01", exact=False)).to_be_visible()
    expect(page.get_by_text("已上车，接驾结束")).to_be_visible()
    expect(page.get_by_text("08:09:00", exact=False)).to_be_visible()
    expect(page.get_by_text("按历史均速估算 · 5 分钟", exact=False)).to_be_visible()
    check_layout(page)
    order = {
        "id": "9007199254740993",
        "order_no": "B01-TEST",
        "status": "COMPLETED",
        "version": 9,
        "actual_fare": "0.00",
    }
    page.route(
        ORDERS,
        lambda route: route.fulfill(
            json={
                "data": {"items": [order], "total": 1, "page": 1, "page_size": 20},
                "trace_id": "b01",
            }
        ),
    )
    # 详情已改为按 ID 授权读取，不能再从分页摘要中取值。
    detail = json.loads(
        subprocess.check_output(
            [
                "node",
                "--input-type=module",
                "-e",
                'import {sampleOrder} from "./src/views/passenger/fixtures.ts"; console.log(JSON.stringify(sampleOrder));',
            ],
            cwd=Path(__file__).resolve().parents[1] / "frontend",
        )
    )
    detail.update(
        order,
        display_status="已完成",
        ended_at=detail["estimated_end_at"],
        paid_at=detail["estimated_end_at"],
        actual_distance_m=1200,
        actual_duration_s=360,
        payment_status="SUCCEEDED",
        fare_difference="-8.00",
        fare_detail=dict(
            detail["estimated_fare_detail"], discount="8.00", total="0.00"
        ),
    )
    page.route(
        "**/api/v1/orders/" + order["id"],
        lambda route: route.fulfill(json={"data": detail, "trace_id": "b01"}),
    )
    link("返回历史行程").click()
    page.get_by_text("B01-TEST", exact=False).click()
    expect(page.get_by_text("¥0.00", exact=True)).to_be_visible()
    expect(page.get_by_text("固定示例", exact=False)).to_have_count(0)
    page.goto(BASE + "/passenger/orders/9007199254740992")
    expect(page.get_by_text("订单不存在或无权查看", exact=False)).to_be_visible()
    page.route(
        "**/api/v1/health",
        lambda route: route.fulfill(
            json={"data": {"status": "ok", "demo": False}, "trace_id": "b01"}
        ),
    )
    page.goto(BASE + "/passenger/orders/example")
    expect(page.get_by_text("订单不存在或无权查看", exact=False)).to_be_visible()
    link("乘客首页").click()
    expect(button("请先选择起终点")).to_be_disabled()
    expect(button("选为起点：北门")).to_have_count(0)
    expect(button("查看预估")).to_have_count(0)
    button("退出登录").click()
    expect(button("登录")).to_be_visible()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        executable = os.getenv("BROWSER_EXECUTABLE")
        browser = playwright.chromium.launch(
            executable_path=executable,
            channel=None if executable else os.getenv("BROWSER_CHANNEL", "msedge"),
            headless=True,
        )
        expect.set_options(timeout=20000)
        page = browser.new_page()
        errors = []
        writes = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on(
            "request",
            lambda req: (
                writes.append(req.url)
                if req.method != "GET"
                and "/api/v1/auth/" not in req.url
                and not req.url.endswith("/api/v1/quotes")
                else None
            ),
        )
        run(page)
        assert not errors, errors
        assert not writes, writes
        browser.close()
        print("B01 passenger smoke passed")
