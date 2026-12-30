"""B90 乘客验收。只启动临时演示库，拒绝连接已经运行的服务。"""

import argparse
import json
import os
import secrets
import socket
import sqlite3
import subprocess
import tempfile
import time
from contextlib import ExitStack, closing, contextmanager
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

import smoke_b01
import smoke_b02
import smoke_b03
import smoke_b04
import smoke_b07
import smoke_b08
from dev import backend, frontend, python, root, vite
from playwright.sync_api import expect, sync_playwright
from smoke_b01 import BASE, check_layout
from smoke_b05 import API

CHINA = timezone(timedelta(hours=8))


def stop(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


@contextmanager
def demo():
    for port in (8000, 5173):
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                raise RuntimeError(f"请先停止占用本机 {port} 端口的服务")
    with tempfile.TemporaryDirectory(prefix="b90-") as folder, ExitStack() as stack:
        path = Path(folder).resolve()
        db = path / "demo.db"
        env = dict(
            os.environ,
            APP_ENV="test",
            DATABASE_URL="sqlite:///" + db.as_posix(),
            PRIVATE_FILE_ROOT=str(path / "private"),
            TEST_PAYMENT_DB=str(path / "pay.db"),
            WEB_ORIGIN=BASE,
            VITE_API_BASE="/api/v1",
            LOGIN_PHONE_LIMIT="100",
            SMS_PROVIDER="test",
            AMAP_WEB_SERVICE_KEY="",
            INTERNAL_EVENTS_PORT="8000",
            INTERNAL_EVENTS_TOKEN=secrets.token_urlsafe(32),
        )
        for args in (["alembic", "upgrade", "head"], ["app.seed"]):
            subprocess.run(
                [python, "-m", *args], cwd=backend, env=env, check=True, timeout=120
            )
        children = []
        for cwd, cmd in [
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
                    "8000",
                    "--no-access-log",
                ],
            ),
            (frontend, ["node", vite, "--strictPort"]),
            (
                backend,
                [
                    python,
                    "-m",
                    "app.workers",
                    "--publish-events",
                    "--scan-orders",
                    "--watch",
                ],
            ),
        ]:
            child = subprocess.Popen(
                cmd,
                cwd=cwd,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            stack.callback(stop, child)
            children.append(child)

        def check():
            if any(p.poll() is not None for p in children):
                raise RuntimeError("临时 API、Vite 或 worker 已退出，请检查依赖和端口")

        deadline = time.monotonic() + 100
        while time.monotonic() < deadline:
            check()
            try:
                with urlopen(API + "/health", timeout=3) as response:
                    if json.load(response)["data"]["demo"] is True:
                        break
            except (URLError, TimeoutError, ConnectionError):
                pass
            time.sleep(0.5)
        else:
            raise TimeoutError("演示服务没有就绪")
        check()
        yield db
        check()


def capture(page, name):
    if target := os.getenv("B90_CAPTURE_DIR"):
        # 仅保存教学数据片段。避开地址栏、订单号、证据文件和分享令牌。
        panel = (
            page.get_by_role("region", name="行程账单")
            if name == "review"
            else page.locator(".panel").first
        )
        panel.screenshot(
            path=Path(target) / (name + ".png"),
            mask=[page.get_by_text("订单号", exact=False)],
            animations="disabled",
        )


def reservation(page):
    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def quote(when):
        page.locator("input[type=datetime-local]").fill(when.strftime("%Y-%m-%dT%H:%M"))
        button("获取正式报价").click()

    page.goto(BASE + "/passenger")
    button("乘客").click()
    button("登录").click()
    page.get_by_role("link", name="预约用车", exact=True).click()
    now = datetime.now(CHINA).replace(second=0, microsecond=0)
    orders = API + "/orders"
    writes = []
    page.on(
        "request",
        lambda r: (
            writes.append(r)
            if r.method == "POST" and r.url in (orders, API + "/quotes")
            else None
        ),
    )
    for delay in (timedelta(minutes=10), timedelta(days=8)):
        quote(now + delay)
        expect(page.get_by_text("请选择 30 分钟后至 7 天内的出发时间")).to_be_visible()
    assert not writes
    when = now + timedelta(hours=2)
    quote(when)
    created = []

    def drop(route):
        result = route.fetch()
        assert result.status == 201
        created.append(result.json()["data"])
        route.abort()

    page.route(orders, drop, times=1)
    book = button("预约叫车")
    expect(book).to_be_enabled()
    book.evaluate("el => {el.click(); el.click()}")
    expect(button("重试原请求")).to_be_visible()
    page.reload()
    with page.expect_response(orders) as replay:
        button("重试原请求").click()
    order = replay.value.json()["data"]
    first, second = [r for r in writes if r.url == orders]
    assert first.post_data_json == second.post_data_json
    assert first.headers["idempotency-key"] == second.headers["idempotency-key"]
    assert first.post_data_json["appointment_at"] == when.isoformat()
    assert order["id"] == created[0]["id"] and order["status"] == "SCHEDULED"
    assert datetime.fromisoformat(order["dispatch_at"]) == when - timedelta(minutes=15)
    assert datetime.fromisoformat(order["accept_deadline"]) == when + timedelta(
        minutes=10
    )
    expect(page.get_by_role("heading", name="待预约派单")).to_be_visible()
    check_layout(page)
    capture(page, "reservation")
    page.goto(BASE + "/passenger/reservation")
    quote(when + timedelta(minutes=1))
    with page.expect_response(orders) as conflict:
        book.click()
    assert conflict.value.status == 409
    assert conflict.value.json()["error"]["code"] == "RESERVATION_CONFLICT"
    expect(page.get_by_text("与本人未结束订单", exact=False)).to_be_visible()
    page.goto(BASE + "/passenger/orders/" + order["id"])
    button("取消订单").click()
    page.get_by_label("取消原因").fill("预约时间变更")
    with page.expect_response(orders + "/" + order["id"] + "/cancel") as cancelled:
        button("确认取消").click()
    assert cancelled.value.json()["data"]["status"] == "CANCELLED"
    expect(page.get_by_role("heading", name="已取消")).to_be_visible()
    return order["id"]


def dispatch(page, order, get, post):
    # 真正断开已鉴权的 Socket。离线时 HTTP 也不可用，司机通过独立 API 会话上报。
    connected = page.get_by_text("实时推送已连接")
    expect(connected).to_be_visible()
    page.context.set_offline(True)
    try:
        page.evaluate("window.rideSocket.close(4000)")
        expect(page.get_by_text("每 3 秒自动刷新行程状态")).to_be_visible()
        expect(page.get_by_text("刷新失败", exact=False)).to_be_visible()
        expect(page.get_by_role("button", name="取消订单", exact=True)).to_be_disabled()
        capture(page, "offline")
        receipt = post(
            "/drivers/me/locations",
            longitude=117.1,
            latitude=39.1,
            coord_system="GCJ02",
            collected_at=datetime.now(UTC).isoformat(),
            source="SIMULATED",
        )
        assert receipt["status"] == "ACCEPTED"
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            offer = get("/drivers/me")["pending_offer"]
            if offer:
                break
            page.wait_for_timeout(300)
        else:
            raise AssertionError("D09 未在位置有效期内给出指派")
        assert offer["order_id"] == order["id"]
    finally:
        page.context.set_offline(False)
    expect(page.get_by_role("heading", name="等待司机应答")).to_be_visible()
    expect(connected).to_be_visible()
    expect(page.get_by_text("刷新失败", exact=False)).to_have_count(0)
    return {"expected_version": offer["expected_version"], "offer_id": offer["id"]}


def ride(page, driver):
    page.add_init_script("""
        window.WebSocket = class extends WebSocket {
          constructor(...args) {
            super(...args);
            if (new URL(this.url).pathname === '/api/v1/ws') window.rideSocket = this;
          }
        };
    """)
    identity = smoke_b07.run(page, driver, dispatch=dispatch)
    capture(page, "review")
    return identity


def eta(page):
    case = root / "docs/api/d01/fixtures/order-accepted.json"
    result = json.loads(case.read_text(encoding="utf8"))
    path = "/orders/" + result["data"]["id"]
    page.goto(BASE + "/passenger")
    page.get_by_role("button", name="乘客", exact=True).click()
    page.get_by_role("button", name="登录", exact=True).click()
    expect(page.get_by_role("button", name="获取正式报价")).to_be_visible()
    page.route(API + path, lambda r: r.fulfill(json=result))
    page.goto(BASE + "/passenger" + path)
    for text in [
        "08:00:00",
        "08:06:00",
        "随机森林预测 · 6 分钟",
        "08:34:00",
        "按历史均速估算 · 28 分钟",
    ]:
        expect(page.get_by_text(text, exact=False).first).to_be_visible()
    check_layout(page)


def ticket_audit(page, scheduled):
    """复用 B08 真实投诉，另通过测试账号核验爽约与申诉，私有材料只在内存比对。"""
    api = page.request

    def data(response):
        assert response.ok, response.status
        return response.json()["data"]

    def login(number):
        result = data(
            api.post(
                API + "/auth/login",
                data={"phone": "1990000000" + number, "password": "RideDemo!26"},
            )
        )
        return {"Authorization": "Bearer " + result["access_token"]}

    passenger, admin = login("1"), login("3")
    (complaint,) = data(api.get(API + "/tickets", headers=passenger))["items"]
    assert complaint["ticket_type"] == "COMPLAINT"
    resolved = []
    for kind in ("COMPLAINT", "NO_SHOW", "APPEAL"):
        if kind == "COMPLAINT":
            ticket = complaint
        else:
            evidence = data(
                api.post(
                    API + "/files",
                    headers=passenger,
                    multipart={
                        "purpose": "EVIDENCE",
                        "file": {
                            "name": "evidence.png",
                            "mimeType": "image/png",
                            "buffer": smoke_b08.IMAGE,
                        },
                    },
                )
            )
            ticket = data(
                api.post(
                    API + "/tickets",
                    headers=passenger,
                    data={
                        "order_id": scheduled,
                        "ticket_type": kind,
                        "content": "请核对本次预约记录。",
                        "evidence_file_ids": [evidence["file_id"]],
                    },
                )
            )
        path = "/tickets/" + ticket["id"]

        before = data(api.get(API + path, headers=passenger))
        assert before["status"] == "OPEN" and before["evidence_file_ids"]
        file_url = API + "/files/" + before["evidence_file_ids"][0]
        assert api.get(file_url, headers=admin).status == 404
        data(
            api.post(
                API + path + "/events",
                headers=admin,
                data={"event_type": "COMMENT", "content": "受理核对"},
            )
        )
        evidence = api.get(file_url, headers=admin)
        assert evidence.ok and evidence.body().startswith(b"\x89PNG")
        data(
            api.post(
                API + "/admin" + path + "/resolve",
                headers=admin,
                data={
                    "decision": "RESOLVED",
                    "reason": "演示记录已核实",
                    "expected_status": "PROCESSING",
                },
            )
        )
        after = data(api.get(API + path, headers=passenger))
        assert after["ticket_type"] == kind and after["status"] == "RESOLVED"
        assert after["evidence_file_ids"] == before["evidence_file_ids"]
        assert after["events"][:-2] == before["events"]
        assert [e["event_type"] for e in after["events"][-2:]] == [
            "COMMENT",
            "RESOLVED",
        ]
        assert api.get(file_url, headers=passenger).body() == evidence.body()
        resolved.append(kind)
    return resolved


def verify(db, appointment, ride_id):
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:

        def events(identity):
            return [
                row[0]
                for row in conn.execute(
                    "SELECT to_status FROM order_status_log WHERE order_id=? ORDER BY id",
                    (identity,),
                )
            ]

        scheduled, immediate = events(appointment), events(ride_id)
        assert scheduled == ["SCHEDULED", "CANCELLED"], scheduled
        assert immediate == [
            "DISPATCHING",
            "OFFERED",
            "ACCEPTED",
            "ARRIVED",
            "IN_TRIP",
            "WAIT_PAYMENT",
            "COMPLETED",
        ], immediate
        counts = conn.execute(
            """
            SELECT (SELECT count(*) FROM ride_order WHERE order_type='RESERVATION'),
                (SELECT count(*) FROM payment_record WHERE order_id=? AND status='SUCCEEDED'),
                (SELECT count(*) FROM settlement_entry WHERE order_id=? AND entry_type='INCOME'),
                (SELECT count(*) FROM review WHERE order_id=?)
            """,
            (ride_id, ride_id, ride_id),
        ).fetchone()
        assert counts == (1, 1, 1, 1), counts
    return {
        "reservation": scheduled,
        "ride": immediate,
        "counts": dict(
            zip(
                ["reservations", "successful_payments", "income_entries", "reviews"],
                counts,
                strict=True,
            )
        ),
    }


def run(browser, db):
    passed = []

    def case(label, scenario, pages=1):
        print("B90", label, flush=True)
        expect.set_options(timeout=30000)
        errors, requests = [], []
        with ExitStack() as stack:
            sessions = []
            for _ in range(pages):
                page = browser.new_page(timezone_id="America/Los_Angeles")
                stack.callback(page.context.close)
                page.set_default_timeout(30000)
                page.on("request", lambda req: requests.append((req.method, req.url)))
                page.on("pageerror", lambda e: errors.append(str(e)))
                sessions.append(page)
            value = scenario(*sessions)
            assert not errors, errors
            if scenario == smoke_b01.run:
                assert all(
                    method == "GET" or "/api/v1/auth/" in url or url == API + "/quotes"
                    for method, url in requests
                )
            if scenario == smoke_b03.run:
                assert all(
                    "/demo/route" not in url
                    and not (method == "POST" and "/orders" in url)
                    for method, url in requests
                )
            if scenario == smoke_b04.run:
                writes = [url for method, url in requests if method == "POST"]
                assert writes.count(API + "/orders") == 3
                assert sum(url.endswith("/cancel") for url in writes) == 1
        passed.append(label)
        return value

    case("B03", smoke_b03.run)
    case("B01", smoke_b01.run)
    case("B02", smoke_b02.run)
    case("B04", smoke_b04.run)
    scheduled = case("B06", reservation)
    completed = case("B05+B07+B09+D09", ride, 2)
    case("AC-14 fixture", eta)
    case("B08", smoke_b08.run, 2)
    tickets = case("AC-12 API", lambda page: ticket_audit(page, scheduled))
    return {
        "browser": "Chromium " + browser.version,
        "database": "SQLite demo",
        "passed": passed,
        "evidence": {
            **verify(db, scheduled, completed),
            "resolved_with_evidence": tickets,
        },
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="全程通过后新建脱敏 JSON 记录")
    args = parser.parse_args()
    if (
        not __debug__
        or os.getenv("B04_ONLINE_DRIVER") == "1"
        or os.getenv("B08_CAPTURE_DIR")
    ):
        parser.error("请使用普通 Python，并清除 B04_ONLINE_DRIVER 和 B08_CAPTURE_DIR")
    if target := os.getenv("B90_CAPTURE_DIR"):
        Path(target).mkdir(parents=True, exist_ok=False)
    if args.report and args.report.exists():
        parser.error("请指定新的报告文件名")
    with demo() as db, sync_playwright() as pw:
        executable = os.getenv("BROWSER_EXECUTABLE")
        browser = pw.chromium.launch(
            executable_path=executable,
            channel=None if executable else os.getenv("BROWSER_CHANNEL", "msedge"),
            headless=True,
        )
        try:
            report = run(browser, db)
        finally:
            browser.close()
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    if args.report:
        with args.report.open("x", encoding="utf8") as f:
            print(payload, file=f)
    print(payload)


if __name__ == "__main__":
    main()
