"""Exercise the passenger home map using a local demo login and synthetic order snapshots."""

from datetime import UTC, datetime, timedelta

from playwright.sync_api import expect, sync_playwright


def check_home_map(page):
    origin = {
        "longitude": 117.2,
        "latitude": 39.1,
        "coord_system": "GCJ02",
        "name": "上车点",
    }
    end = dict(origin, longitude=117.22, name="目的地")
    order = {
        "id": "234",
        "status": "ARRIVED",
        "origin": origin,
        "destination": end,
        "service_route": {"polyline": [origin, end]},
        "position": None,
    }

    def snapshot(route):
        route.fulfill(json={"data": order})

    page.route("**/me/active-order?*", snapshot)
    page.route("**/map/static-map?*", lambda route: route.abort())
    page.goto("http://127.0.0.1:5173/login?localDemo=passenger")
    notice = page.get_by_role("region", name="恢复未完成行程")
    expect(notice).to_be_visible()
    marker = page.get_by_role("img", name="我的乘车位置", exact=True)
    expect(marker).to_have_count(0)
    order["status"] = "IN_TRIP"
    expect(page.get_by_text("等待车辆定位", exact=True)).to_be_visible(timeout=9000)
    order["position"] = dict(
        origin, source="REAL", collected_at=datetime.now(UTC).isoformat()
    )
    expect(marker).to_be_visible(timeout=9000)
    page.get_by_role("button", name="展开地图").click()
    start = page.get_by_role("dialog").locator('[aria-label="起点"]')
    previous = start.get_attribute("style")
    order["position"].update(
        longitude=117.205, collected_at=datetime.now(UTC).isoformat()
    )
    expect(start).not_to_have_attribute("style", previous, timeout=9000)
    order["position"]["collected_at"] = (
        datetime.now(UTC) - timedelta(seconds=25)
    ).isoformat()
    expect(page.get_by_role("img", name="我的乘车位置（已过期）")).to_be_visible(
        timeout=9000
    )
    page.get_by_role("button", name="返回首页").click()
    order.update(status="WAIT_PAYMENT", position=None)
    expect(page.get_by_role("button", name="跟随车辆")).to_have_count(0, timeout=9000)
    expect(page.get_by_role("button", name="定位我的上车点")).to_be_visible()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="msedge")
        check_home_map(browser.new_page())
        browser.close()
