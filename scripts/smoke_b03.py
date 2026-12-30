"""本地 B03 验收。使用 D02 开发库报价，高德仅用测试点。"""

import base64
import os
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
from smoke_b01 import BASE, check_layout


def run(page):
    def button(text):
        return page.get_by_role("button", name=text, exact=True)

    def text(phrase):
        return page.get_by_text(phrase, exact=False).first

    page.add_init_script("""
        Object.defineProperty(navigator, 'geolocation', {
          value: {getCurrentPosition: (_,fail) => fail({code:1})}
        })
    """)
    page.goto(BASE + "/passenger")
    button("乘客").click()
    button("登录").click()
    expect(button("获取正式报价")).to_be_enabled()
    button("获取定位").click()
    expect(text("定位权限已拒绝")).to_be_visible()
    button("选为起点：北门").click()
    button("选为终点：体育馆").click()
    check_layout(page)
    # 同一拦截器顺序返回中断和恢复，逐次核验 HTTP 状态及图片解码。
    tiles = "**/api/v1/map/static-map?*"
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFElEQVR4nGOUbE1lwAaYsIoO"
        "WgkAzw4BEwt8M8gAAAAASUVORK5CYII="
    )
    available = False

    def serve_map(route):
        if available:
            route.fulfill(status=200, body=png, content_type="image/png")
        else:
            route.fulfill(status=503, json={})

    page.route(tiles, serve_map)
    with page.expect_response(tiles) as failure:
        button("加载高德底图").click()
    assert failure.value.status == 503
    expect(text("已切回示意图")).to_be_visible()
    available = True
    page.route(
        "**/api/v1/map/reverse-geocode?*",
        lambda r: r.fulfill(
            json={
                "data": {
                    "source": "AMAP",
                    "address": "地图中心测试点",
                    "longitude": 117.104,
                    "latitude": 39.1,
                    "coord_system": "GCJ02",
                }
            }
        ),
        times=1,
    )
    with page.expect_response(tiles) as restored_map:
        button("加载高德底图").click()
    assert restored_map.value.status == 200
    tile = page.get_by_alt_text("高德地图")
    expect(tile).to_be_visible()
    tile.evaluate("img => img.decode()")
    with page.expect_request("**/api/v1/map/reverse-geocode?*") as geocode:
        page.get_by_role("group", name="在地图上选择终点").click()
    params = parse_qs(urlsplit(geocode.value.url).query)
    assert (
        params["coord_system"] == ["GCJ02"]
        and abs(float(params["longitude"][0]) - 117.104) < 0.0001
    )
    expect(text("终 · 地图中心测试点")).to_be_visible()
    button("返回示意图").click()
    page.route(
        "**/api/v1/map/search?*", lambda r: r.fulfill(status=503, json={}), times=1
    )
    page.get_by_label("地点名称").fill("体育")
    button("搜索地点").click()
    expect(text("高德搜索不可用")).to_be_visible()
    button("体育馆 · 本地预设").click()
    with page.expect_response("**/api/v1/quotes") as submitted:
        button("获取正式报价").click()
    response = submitted.value
    body = response.request.post_data_json
    assert (
        body["origin"]["coord_system"] == body["destination"]["coord_system"] == "GCJ02"
    )
    assert body["origin"]["node_id"] is None and "source" not in body["origin"]
    assert body["vehicle_type_id"] and body["departure_at"].endswith("Z")
    assert response.status == 201, response.text()
    quote = response.json()["data"]
    assert quote["route"]["distance_m"] == 1300
    assert quote["service_eta"]["duration_s"] == 182
    assert quote["fare"]["total"] == "8.00"
    expect(text("¥8.00")).to_be_visible()
    expect(page.get_by_role("region", name="正式报价")).to_contain_text("1300 米")
    expect(text("含教学模拟数据")).to_be_visible()
    expect(button("立即叫车")).to_be_enabled()
    check_layout(page)
    reference = {
        "source": "AMAP",
        "distance_m": 1500,
        "duration_s": 600,
        "polyline": quote["route"]["polyline"],
        "updated_at": quote["service_eta"]["updated_at"],
    }
    page.route(
        "**/api/v1/map/reference-driving?*",
        lambda r: r.fulfill(json={"data": reference}),
        times=1,
    )
    button("高德参考路线").click()
    expect(text("高德参考 1500 米")).to_be_visible()
    expect(text("¥8.00")).to_be_visible()
    expect(button("立即叫车")).to_be_enabled()
    changed = dict(
        quote, quote_id="9888", fare=dict(quote["fare"], total="9.00", distance="1.00")
    )
    page.route(
        "**/api/v1/quotes",
        lambda r: r.fulfill(status=201, json={"data": changed}),
        times=1,
    )
    button("重新获取报价").click()
    expect(text("报价已变化")).to_be_visible()
    expect(text("原价 ¥8.00，新价 ¥9.00")).to_be_visible()
    expect(button("立即叫车")).to_be_enabled()
    button("选为终点：孤立站点").click()
    expect(text("¥9.00")).to_have_count(0)
    button("获取正式报价").click()
    expect(text("无法到达终点")).to_be_visible()
    page.get_by_text("手动输入 GCJ02 坐标").click()
    page.get_by_label("经度", exact=True).fill("117.12")
    page.get_by_label("纬度", exact=True).fill("39.11")
    button("设为终点").click()
    button("获取正式报价").click()
    expect(text("80米内没有可用上下车点")).to_be_visible()
    remote = {
        "longitude": 116.4,
        "latitude": 39.9,
        "coord_system": "GCJ02",
        "name": "区外测试点",
        "address": None,
        "source": "AMAP",
    }
    page.route(
        "**/api/v1/map/search?*", lambda r: r.fulfill(json={"data": [remote]}), times=1
    )
    page.get_by_label("地点名称").fill("区外")
    button("搜索地点").click()
    button("区外测试点 · 高德").click()
    button("获取正式报价").click()
    expect(text("超出当前服务区域")).to_be_visible()
    expect(button("立即叫车")).to_have_count(0)
    check_layout(page)
    # 测试授权后的浏览器 GPS 输入与高德转换结果，不访问真实设备位置。
    page.evaluate("""() => {
      navigator.geolocation.getCurrentPosition = ok => ok({
        coords:{longitude:117.105,latitude:39.099,accuracy:8}, timestamp:Date.now()
      })
    }""")
    converted = {
        "longitude": 117.108,
        "latitude": 39.1,
        "coord_system": "GCJ02",
        "address": "定位测试点",
        "source": "AMAP",
    }
    page.route(
        "**/api/v1/map/reverse-geocode?*",
        lambda r: r.fulfill(json={"data": converted}),
        times=1,
    )
    with page.expect_request("**/api/v1/map/reverse-geocode?*") as located:
        button("获取定位").click()
    gps = parse_qs(urlsplit(located.value.url).query)
    assert gps["coord_system"] == ["WGS84"] and gps["longitude"] == ["117.105"]
    expect(text("终 · 定位测试点")).to_be_visible()
    with page.expect_response("**/api/v1/quotes") as restored:
        button("获取正式报价").click()
    target = restored.value.request.post_data_json["destination"]
    assert target["coord_system"] == "GCJ02" and target["longitude"] == 117.108
    assert restored.value.status == 201
    expect(button("立即叫车")).to_be_visible()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        executable = os.getenv("BROWSER_EXECUTABLE")
        browser = playwright.chromium.launch(
            executable_path=executable,
            channel=None if executable else os.getenv("BROWSER_CHANNEL", "msedge"),
            headless=True,
        )
        page = browser.new_page()
        page.set_default_timeout(15000)
        expect.set_options(timeout=15000)
        errors = []
        requests = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda req: requests.append((req.method, req.url)))
        run(page)
        assert not errors, errors
        assert not any(
            "/demo/route" in url or (method == "POST" and "/orders" in url)
            for method, url in requests
        )
        browser.close()
        print("B03 browser acceptance passed with D02")
