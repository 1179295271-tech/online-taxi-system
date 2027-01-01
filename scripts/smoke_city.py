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
            expect(
                page.get_by_role("button", name="输入目的地", exact=False)
            ).to_be_visible(timeout=20000)
            expect(page.locator(".fleet-car")).to_have_count(8)
            expect(
                page.get_by_role("button", name="智能派单", exact=True)
            ).to_have_count(0)
            expect(
                page.get_by_role("button", name="大厅抢单", exact=True)
            ).to_have_count(0)
            layout(page)
            page.screenshot(path=output / "rider-home-desktop.png", full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=output / "rider-home-mobile.png", full_page=True)
            page.get_by_role("button", name="输入目的地", exact=False).click()
            page.get_by_text("演示站点（非真实地址）", exact=True).click()
            page.get_by_role("button", name="东北接驾点", exact=True).click()
            page.get_by_role("button", name="查看车型和优惠价", exact=True).click()
            expect(page.get_by_role("radio")).to_have_count(3, timeout=20000)
            expect(
                page.get_by_role("button", name="立即打车", exact=True)
            ).to_be_enabled()
            expect(page.locator(".coupon-applied")).to_contain_text("已自动选用")
            layout(page)
            page.screenshot(path=output / "rider-cars-desktop.png", full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=output / "rider-cars-mobile.png", full_page=True)
            page.route(
                "**/city/scenarios/*/orders", lambda route: route.abort(), times=1
            )
            page.get_by_role("button", name="立即打车", exact=True).click()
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
            expect(page.locator(".driver-matched h3")).to_contain_text(
                "已接单", timeout=20000
            )
            page.screenshot(path=output / "rider-accepted-mobile.png", full_page=True)
            page.get_by_role("button", name="取消叫车", exact=True).click()
            expect(
                page.get_by_role("button", name="输入目的地", exact=False)
            ).to_be_visible(timeout=10000)
            page.get_by_role("navigation", name="乘客导航").get_by_role(
                "link", name="我的", exact=True
            ).click()
            expect(
                page.get_by_role("link", name="申请退款", exact=False)
            ).to_be_visible()
            layout(page)
            page.screenshot(path=output / "rider-me-desktop.png", full_page=True)
            page.set_viewport_size({"width": 390, "height": 844})
            page.screenshot(path=output / "rider-me-mobile.png", full_page=True)
            page.get_by_role("link", name="申请退款", exact=False).click()
            expect(
                page.get_by_role("heading", name="申请退款", exact=True)
            ).to_be_visible()
            expect(
                page.get_by_text("暂无可申请退款的已支付行程", exact=True)
            ).to_be_visible()
            page.get_by_role("navigation", name="乘客导航").get_by_role(
                "link", name="我的", exact=True
            ).click()
            page.get_by_role("link", name="演示工具", exact=False).click()
            expect(page.get_by_role("heading", name="模拟车队工具")).to_be_visible()
            code = page.locator(".scene-code code").inner_text()
            page.get_by_role(
                "button", name="关闭自动应答，改为手动", exact=True
            ).click()
            page.locator("summary").click()
            page.get_by_role("button", name="模拟司机仅手动接取", exact=True).click()
            dp = driver.new_page()
            dp.on("pageerror", lambda error: errors.append(str(error)))
            dp.goto(BASE)
            dp.get_by_role("button", name="司机", exact=True).click()
            dp.get_by_role("button", name="登录", exact=True).click()
            dp.get_by_role("button", name="进入模拟车队演示", exact=True).click()
            dp.get_by_label("司机场景码").fill(code)
            dp.get_by_role("button", name="加入并开启模拟位置", exact=True).click()
            expect(dp.get_by_text("正在听单", exact=True)).to_be_visible()
            dp.get_by_role("button", name="抢单大厅", exact=True).click()
            expect(
                dp.get_by_text("自主抢单已开启，不参与平台自动匹配。", exact=True)
            ).to_be_visible()
            # Create an order through the actual passenger booking screen; only the
            # driver's own preference selects hall participation.
            page.get_by_role("link", name="返回叫车", exact=True).click()
            page.get_by_role("button", name="输入目的地", exact=False).click()
            page.get_by_text("演示站点（非真实地址）", exact=True).click()
            page.get_by_role("button", name="东北接驾点", exact=True).click()
            page.get_by_role("button", name="查看车型和优惠价", exact=True).click()
            expect(
                page.get_by_role("button", name="立即打车", exact=True)
            ).to_be_enabled(timeout=20000)
            page.get_by_role("button", name="立即打车", exact=True).click()
            expect(dp.get_by_role("button", name="立即抢单", exact=True)).to_be_enabled(
                timeout=15000
            )
            layout(dp)
            dp.screenshot(path=output / "driver-hall.png", full_page=True)
            dp.set_viewport_size({"width": 390, "height": 844})
            dp.screenshot(path=output / "driver-mobile.png", full_page=True)
            dp.get_by_role("button", name="立即抢单", exact=True).click()
            expect(page.locator(".driver-matched h3")).to_contain_text(
                "司机陈师傅 已接单", timeout=15000
            )
            page.get_by_role("button", name="取消叫车", exact=True).click()
            expect(
                page.get_by_role("button", name="输入目的地", exact=False)
            ).to_be_visible()
            dp.get_by_role("button", name="平台派单", exact=True).click()
            expect(
                dp.get_by_text(
                    "平台派单已开启，系统综合接驾效率与服务质量为你匹配。", exact=True
                )
            ).to_be_visible()
            page.get_by_role("button", name="输入目的地", exact=False).click()
            page.get_by_text("演示站点（非真实地址）", exact=True).click()
            page.get_by_role("button", name="东北接驾点", exact=True).click()
            page.get_by_role("button", name="查看车型和优惠价", exact=True).click()
            expect(
                page.get_by_role("button", name="立即打车", exact=True)
            ).to_be_enabled(timeout=20000)
            page.get_by_role("button", name="立即打车", exact=True).click()
            expect(
                dp.get_by_role("button", name="接受平台派单", exact=True)
            ).to_be_visible(timeout=15000)
            dp.get_by_role("button", name="接受平台派单", exact=True).click()
            expect(page.locator(".driver-matched h3")).to_contain_text(
                "司机陈师傅 已接单", timeout=15000
            )
            page.get_by_role("button", name="取消叫车", exact=True).click()
            page.reload()
            expect(
                page.get_by_role("button", name="输入目的地", exact=False)
            ).to_be_visible()
            assert not errors, errors
            print(
                "City browser smoke passed: map home, coupon-inclusive vehicle quotes, interrupted booking recovery, automatic simulated acceptance, My services/refund eligibility, driver preference hall/platform, real driver grab/offer acceptance, 320/390/820/1440px layouts."
            )
            print(output)


if __name__ == "__main__":
    main()
