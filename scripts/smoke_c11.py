"""仅用于本机独立演示库。要求已有成功的 FULL 和运行中的 D12 worker，会登记一项路径实验。"""

import os
import re
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from smoke_b01 import BASE, check_layout

PATH = "/admin/algorithm-runs"
API = BASE + "/api/v1" + PATH


def capture(page, name):
    if target := os.getenv("C11_CAPTURE_DIR"):
        page.screenshot(path=Path(target) / (name + ".png"), full_page=True)


def review(page):
    def button(name):
        return page.get_by_role("button", name=name, exact=True)

    page.goto(BASE + "/admin")
    button("管理员").click()
    button("登录").click()
    page.get_by_role("link", name="算法实验", exact=True).click()
    page.get_by_role("link", name="运营报表", exact=True).click()
    expect(page).to_have_url(BASE + "/admin/reports")
    expect(page.locator(".lab")).to_have_count(0)
    page.get_by_role("link", name="算法实验", exact=True).click()
    page.get_by_label("筛选实验类型").select_option("FULL")
    page.get_by_label("筛选状态").select_option("SUCCEEDED")
    page.locator(".config summary").click()
    expect(page.locator(".config")).to_contain_text("SHA-256")
    expect(page.locator(".config")).to_contain_text("dispatch.jsonl")
    page.locator(".config summary").click()
    for name, file in zip(
        ("派单对比", "ETA 误差", "路径校验", "派单性能"),
        ("dispatch", "eta-predictions", "routes", "performance"),
        strict=True,
    ):
        button(name).click()
        expect(page.locator(".evidence")).to_contain_text(file + ".jsonl")
        button("核验统计").click()
        expect(page.locator(".evidence .success")).to_contain_text(
            "核验一致", timeout=120000
        )
        print(name, page.locator(".evidence .success").inner_text())
        check_layout(page)
        page.set_viewport_size({"width": 1350, "height": 1030})
        if file in ("dispatch", "performance"):
            capture(page, file)
        if file == "dispatch":
            page.get_by_label("图表指标").select_option(label="接单成功率（%）")
            button("查看原始记录").click()
            expect(page.locator(".raw-body")).to_contain_text("input_sha256")
            button("下一页记录").click()
            expect(page.locator(".raw-body")).to_contain_text("第 11 行")
            capture(page, "evidence")
            button("上一页记录").click()
            expect(page.locator(".raw-body")).to_contain_text("第 1 行")
            button("关闭").click()

    # Simulate a missing artifact without touching any real files.
    page.route(
        re.compile(r"/algorithm-runs/\d+\?.*artifact="),
        lambda route: route.fulfill(
            status=503, json={"error": {"code": "EXPERIMENT_ARTIFACT_INVALID"}}
        ),
        times=1,
    )
    button("核验统计").click()
    expect(page.locator(".evidence [role=alert]")).to_contain_text("摘要不符")
    button("核验统计").click()
    expect(page.locator(".evidence .success")).to_contain_text("核验一致")

    # Return one interrupted detail, preserving the actual API record and list.
    def interrupted(route):
        response = route.fetch()
        payload = response.json()
        payload["data"].update(
            status="FAILED",
            failure_code="WORKER_INTERRUPTED",
            artifacts=[],
            metrics=None,
        )
        route.fulfill(response=response, json=payload)

    page.route(re.compile(r"/algorithm-runs/\d+$"), interrupted, times=1)
    button("刷新").click()
    expect(page.locator(".failure")).to_contain_text("WORKER_INTERRUPTED")
    expect(page.locator(".evidence")).to_have_count(0)
    button("刷新").click()
    expect(page.locator(".tabs")).to_be_visible()

    # Lose the response after a real 202, reload and replay the exact same command.
    receipts = []

    def lose_first(route):
        assert route.request.method == "POST"
        response = route.fetch()
        assert response.status == 202
        receipt = response.json()["data"]
        assert set(receipt) == {"run_id", "status"}
        receipts.append(
            (route.request.headers["idempotency-key"], route.request.post_data, receipt)
        )
        if len(receipts) == 1:
            route.abort()
        else:
            route.fulfill(response=response)

    page.route(API, lose_first)
    button("新建实验").click()
    page.locator(".create-run select").select_option("ROUTING")
    page.get_by_label("数据集版本").fill(os.getenv("C11_DATASET", "d11-seed42-v1"))
    button("启动实验").click()
    expect(button("重试原请求")).to_be_visible()
    page.reload()
    button("确认提交结果").click()
    button("重试原请求").click()
    expect(page.locator(".create-run")).not_to_be_visible()
    assert len(receipts) == 2 and receipts[0] == receipts[1]
    expect(page.locator(".run-title")).to_contain_text("#" + receipts[0][2]["run_id"])
    expect(page.locator(".detail .SUCCEEDED")).to_be_visible(timeout=60000)
    expect(page.locator(".evidence")).to_contain_text("routes.jsonl")


def restrict(driver):
    driver.goto(BASE + PATH)
    expect(driver).to_have_url(BASE + "/login")
    driver.get_by_role("button", name="司机", exact=True).click()
    driver.get_by_role("button", name="登录", exact=True).click()
    expect(driver).to_have_url(BASE + "/driver")
    driver.goto(BASE + PATH)
    expect(driver).to_have_url(BASE + "/driver")
    expect(driver.locator(".lab")).to_have_count(0)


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
        restrict(pages[1])
        review(pages[0])
        assert not errors, errors
        browser.close()
        print(
            "C11 roles, artifacts, statistics, failure states and 202 recovery passed"
        )
