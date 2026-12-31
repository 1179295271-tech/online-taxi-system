"""City dispatch UI integration, isolated SQLite/API/Vite on ports 8015/5185.

Uses an installed Edge, never reads real location or changes existing orders.
Run with backend/.venv/Scripts/python.exe scripts/smoke_city.py.
"""

import json
import os
import socket
import subprocess
import tempfile
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from dev import backend, frontend, python, root, vite
from playwright.sync_api import expect, sync_playwright

BASE = "http://127.0.0.1:5185"
API = "http://127.0.0.1:8015/api/v1"


def stop(child):
    if child.poll() is None:
        subprocess.run(
            ["taskkill", "/PID", str(child.pid), "/T", "/F"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        child.wait(timeout=10)


def layout(page):
    for width in (320, 390, 820, 1440):
        page.set_viewport_size({"width": width, "height": 960})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), (
            width,
            page.url,
        )
    page.set_viewport_size({"width": 1440, "height": 1050})


def main():
    for port in (8015, 5185):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(
                    f"Port {port} is in use; choose a free isolated test port"
                )
    output = root / "outputs/city-preview"
    output.mkdir(parents=True, exist_ok=True)
    with (
        tempfile.TemporaryDirectory(prefix="ride-city-") as folder,
        ExitStack() as stack,
    ):
        env = dict(
            os.environ,
            APP_ENV="test",
            DATABASE_URL="sqlite:///" + (Path(folder) / "city.db").as_posix(),
            WEB_ORIGIN=BASE,
            VITE_API_BASE=API,
            AMAP_WEB_SERVICE_KEY="",
            LOGIN_PHONE_LIMIT="100",
        )
        subprocess.run(
            [python, "-m", "app.seed", "--migrate"], cwd=backend, env=env, check=True
        )
        for cwd, args in [
            (
                backend,
                [
                    python,
                    "-m",
                    "uvicorn",
                    "app.main:app",
                    "--host",
                    "127.0.0.1",
                    "--port",
                    "8015",
                ],
            ),
            (frontend, ["node", vite, "--port", "5185", "--strictPort"]),
        ]:
            log = stack.enter_context(
                (output / ("api.log" if cwd == backend else "vite.log")).open(
                    "w", encoding="utf8"
                )
            )
            child = subprocess.Popen(
                args,
                cwd=cwd,
                env=env,
                stdout=log,
                stderr=log,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            stack.callback(stop, child)
        for _ in range(100):
            try:
                with urlopen(API + "/health", timeout=2) as response:
                    assert json.load(response)["data"]["demo"]
                with urlopen(BASE, timeout=2):
                    break
            except (URLError, TimeoutError):
                time.sleep(0.3)
        else:
            raise TimeoutError("Temporary city services failed to start")
        with ExitStack() as browser_stack:
            playwright = browser_stack.enter_context(sync_playwright())
            browser = playwright.chromium.launch(channel="msedge", headless=True)
            browser_stack.callback(browser.close)
            passenger = browser.new_context(viewport={"width": 1440, "height": 1050})
            driver = browser.new_context(viewport={"width": 1440, "height": 1050})
            page = passenger.new_page()
            errors = []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.goto(BASE)
            page.get_by_role("button", name="乘客", exact=True).click()
            page.get_by_role("button", name="登录", exact=True).click()
            page.get_by_role("button", name="开启城市出行", exact=True).click()
            expect(page.get_by_role("heading", name="司机模拟控制台")).to_be_visible()
            expect(page.locator(".fleet-car")).to_have_count(8)
            layout(page)
            page.screenshot(path=output / "passenger-desktop.png", full_page=True)
            page.get_by_role("button", name="确认路线与预估费用", exact=True).click()
            expect(
                page.get_by_role("button", name="确认并呼叫快车", exact=True)
            ).to_be_enabled()
            page.route(
                "**/city/scenarios/*/orders", lambda route: route.abort(), times=1
            )
            page.get_by_role("button", name="确认并呼叫快车", exact=True).click()
            expect(
                page.get_by_role("button", name="恢复叫车结果", exact=True)
            ).to_be_enabled()
            saved = page.evaluate(
                "Object.entries(sessionStorage).find(([key]) => key.startsWith('city-booking:'))?.[1]"
            )
            assert saved
            page.reload()
            expect(
                page.get_by_role("button", name="恢复叫车结果", exact=True)
            ).to_be_enabled()
            with page.expect_request("**/city/scenarios/*/orders") as recovered:
                page.get_by_role("button", name="恢复叫车结果", exact=True).click()
            assert (
                recovered.value.headers["idempotency-key"] == json.loads(saved)["key"]
            )
            expect(
                page.get_by_role("button", name="接受指派", exact=True)
            ).to_be_visible(timeout=15000)
            page.get_by_role("button", name="拒绝", exact=True).click()
            expect(page.get_by_text("司机拒绝指派", exact=True)).to_be_visible()
            expect(
                page.get_by_role("button", name="接受指派", exact=True)
            ).to_be_visible(timeout=15000)
            page.get_by_role("button", name="接受指派", exact=True).click()
            expect(page.get_by_text("司机已接单", exact=True).first).to_be_visible()
            page.screenshot(path=output / "passenger-dispatch.png", full_page=True)
            page.get_by_role("button", name="取消本次叫车", exact=True).click()
            expect(page.get_by_role("heading", name="快车 · 现在出发")).to_be_visible()
            page.get_by_role("button", name="大厅抢单", exact=True).click()
            page.get_by_role("button", name="确认路线与预估费用", exact=True).click()
            page.get_by_role("button", name="确认并呼叫快车", exact=True).click()
            expect(
                page.get_by_role("button", name="模拟司机抢单", exact=True).first
            ).to_be_visible(timeout=15000)
            code = page.locator(".scene-code code").inner_text()
            dp = driver.new_page()
            dp.on("pageerror", lambda error: errors.append(str(error)))
            dp.goto(BASE)
            dp.get_by_role("button", name="司机", exact=True).click()
            dp.get_by_role("button", name="登录", exact=True).click()
            dp.get_by_label("司机场景码").fill(code)
            dp.get_by_role("button", name="加入并开启模拟位置", exact=True).click()
            expect(dp.get_by_text("正在听单", exact=True)).to_be_visible()
            dp.get_by_role("button", name="抢单大厅", exact=True).click()
            expect(
                dp.get_by_role("button", name="立即抢单", exact=True)
            ).to_be_enabled()
            layout(dp)
            dp.screenshot(path=output / "driver-hall.png", full_page=True)
            dp.set_viewport_size({"width": 390, "height": 844})
            dp.screenshot(path=output / "driver-mobile.png", full_page=True)
            dp.get_by_role("button", name="立即抢单", exact=True).click()
            expect(
                dp.get_by_text("你有一笔服务中的订单", exact=True)
            ).not_to_be_visible()
            expect(page.get_by_text("司机陈师傅 已接单", exact=True)).to_be_visible(
                timeout=15000
            )
            page.set_viewport_size({"width": 390, "height": 844})
            layout(page)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=output / "passenger-mobile.png", full_page=True)
            page.get_by_role("button", name="取消本次叫车", exact=True).click()
            expect(page.get_by_role("heading", name="快车 · 现在出发")).to_be_visible()
            page.reload()
            expect(page.get_by_role("heading", name="司机模拟控制台")).to_be_visible()
            page.get_by_label("选择城市").fill("成都")
            page.get_by_role("button", name="应用城市与车队", exact=True).click()
            expect(page.get_by_text("成都 · 附近车辆", exact=True)).to_be_visible()
            assert not errors, errors
            print(
                "City browser smoke passed: interrupted booking recovery with original key, platform, reject/rematch, accept, cancel, hall, driver join/grab, reload/city switch, 320/390/820/1440px layouts."
            )
            print(output)


if __name__ == "__main__":
    main()
