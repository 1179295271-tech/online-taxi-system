"""B03 在真实鉴权与接口层测试，仅替换对高德的外部网络请求。"""

import json
import socket
from unittest.mock import MagicMock
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.core.config import settings
from app.integrations.amap import service
from app.main import app
from app.seed import DEMO_PASSWORD

client = TestClient(app)
base = "/api/v1/map/"


@pytest.mark.parametrize("ipv4_reachable", [True, False])
def test_map_connects_over_ipv4_first_and_falls_back_to_ipv6(monkeypatch, ipv4_reachable):
    target4 = ("192.0.2.1", 443)
    target6 = ("2001:db8::1", 443, 0, 0)
    endpoints = [
        (socket.AF_INET6, socket.SOCK_STREAM, 6, "", target6),
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", target4),
    ]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: endpoints)
    v4, v6 = MagicMock(), MagicMock()
    if not ipv4_reachable:
        v4.connect.side_effect = TimeoutError()
    factory = MagicMock(side_effect=[v4, v6])
    monkeypatch.setattr(socket, "socket", factory)
    result = service._connect_map_socket(("restapi.amap.com", 443), 3)
    assert factory.call_args_list[0].args[0] == socket.AF_INET
    v4.connect.assert_called_once_with(target4)
    if ipv4_reachable:
        assert result is v4 and factory.call_count == 1
    else:
        v4.close.assert_called_once()
        v6.connect.assert_called_once_with(target6)
        assert result is v6


point = {"longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02"}
trip = {
    "origin_lng": 117.1,
    "origin_lat": 39.1,
    "destination_lng": 117.108,
    "destination_lat": 39.1,
    "coord_system": "GCJ02",
}


@pytest.fixture(scope="module")
def roles():
    def login(n):
        response = client.post(
            "/api/v1/auth/login", json={"phone": f"1990000000{n}", "password": DEMO_PASSWORD}
        )
        return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}

    return [login(n) for n in (1, 2, 3)]


@pytest.fixture
def provider(monkeypatch):
    from app.integrations.amap.cache import clear

    clear()
    monkeypatch.setattr(settings, "amap_web_service_key", SecretStr("only-in-server"))
    stub = MagicMock()
    monkeypatch.setattr(service, "HTTPSConnection", stub)
    connection = stub.return_value
    response = connection.getresponse.return_value.__enter__.return_value
    response.status = 200
    return connection, response


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("cities", {}),
        ("search", {"keyword": "图书馆"}),
        ("reverse-geocode", point),
        ("reference-driving", trip),
        ("static-map", dict(point, zoom=15)),
    ],
)
def test_roles_missing_key_and_server_only(roles, provider, monkeypatch, path, params):
    def send(headers):
        return client.get(base + path, params=params, headers=headers)

    assert send({}).status_code == 401
    assert send(roles[2]).status_code == 403
    monkeypatch.setattr(settings, "amap_web_service_key", None)
    for headers in roles[:2]:
        result = send(headers)
        assert result.status_code == 503
        assert result.json()["error"]["code"] == "MAP_UNAVAILABLE"
    provider[0].request.assert_not_called()


def test_search(roles, provider):
    connection, response = provider
    response.read.return_value = b'{"status":"1","pois":[{"name":"A","location":"117.1,39.1","address":[]},{"name":"bad","location":"nan,1"}]}'
    result = client.get(
        base + "search", params={"keyword": "北门", "region": "天津市"}, headers=roles[1]
    )
    assert result.json()["data"] == [dict(point, name="A", address=None, source="AMAP")]
    url = urlsplit(connection.request.call_args.args[1])
    assert url.path == "/v5/place/text"
    assert parse_qs(url.query)["key"] == ["only-in-server"]
    assert parse_qs(url.query)["keywords"] == ["北门"]
    assert parse_qs(url.query)["region"] == ["天津市"]
    assert parse_qs(url.query)["city_limit"] == ["false"]
    assert "only-in-server" not in result.text
    assert result.headers["cache-control"] == "no-store"
    response.read.return_value = b'{"status":"1","pois":[]}'
    assert client.get(base + "search?keyword=unknown", headers=roles[0]).json()["data"] == []


def test_national_search_displays_region(roles, provider):
    connection, response = provider
    response.read.return_value = json.dumps(
        {
            "status": "1",
            "pois": [
                {
                    "name": "成都东站",
                    "location": "104.14,30.63",
                    "pname": "四川省",
                    "cityname": "成都市",
                    "adname": "成华区",
                    "address": [],
                }
            ],
        }
    ).encode()
    result = client.get(base + "search", params={"keyword": "成都东站"}, headers=roles[0])
    assert result.json()["data"][0]["address"] == "四川省成都市成华区"
    assert "region" not in parse_qs(urlsplit(connection.request.call_args.args[1]).query)


def test_city_catalog_uses_administrative_centres(roles, provider):
    connection, response = provider
    city = {"name": "石家庄市", "adcode": "130100", "center": "114.5,38.0"}
    provinces = [
        {"name": "河北省", "districts": [city]},
        {
            "name": "天津市",
            "adcode": "120000",
            "center": "117.2,39.1",
            "districts": [{"name": "天津城区"}],
        },
    ]
    response.read.return_value = json.dumps(
        {"status": "1", "districts": [{"districts": provinces}]}
    ).encode()
    for _ in range(2):
        data = client.get(base + "cities", headers=roles[0]).json()["data"]
        assert [(c["name"], c["province"]) for c in data] == [
            ("石家庄市", "河北省"),
            ("天津市", "天津市"),
        ]
        assert data[0]["longitude"] == 114.5 and data[0]["adcode"] == "130100"
    assert connection.request.call_count == 1


@pytest.mark.parametrize("system", ["WGS84", "GCJ02"])
def test_reverse_converts_only_gps(roles, provider, system):
    connection, response = provider
    replies = [b'{"status":"1","regeocode":{"formatted_address":[]}}']
    if system == "WGS84":
        replies.insert(0, b'{"status":"1","locations":"117.108,39.1"}')
    response.read.side_effect = replies
    result = client.get(
        base + "reverse-geocode", params=dict(point, coord_system=system), headers=roles[0]
    )
    converted = 117.108 if system == "WGS84" else 117.1
    assert result.json()["data"] == dict(point, longitude=converted, address=None, source="AMAP")
    assert connection.request.call_count == len(replies)
    url = urlsplit(connection.request.call_args.args[1])
    assert parse_qs(url.query)["location"] == [f"{converted:.6f},39.100000"]


def test_route_is_reference_only(roles, provider):
    path = {
        "steps": [{"polyline": "117.1,39.1;117.104,39.1"}, {"polyline": "117.104,39.1;117.108,39.1"}],
        "cost": {"duration": "250"},
        "distance": "1350",
    }
    response = provider[1]
    response.read.return_value = json.dumps({"status": "1", "route": {"paths": [path]}}).encode()
    result = client.get(base + "reference-driving", params=trip, headers=roles[1]).json()["data"]
    assert result["duration_s"] == 250 and result["distance_m"] == 1350
    assert len(result["polyline"]) == 3 and result["source"] == "AMAP"
    assert "quote_id" not in result and "fare" not in result
    from app.integrations.amap.cache import clear

    clear()
    response.read.return_value = b'{"status":"1","route":{"paths":[]}}'
    missing = client.get(base + "reference-driving", params=trip, headers=roles[0])
    assert missing.status_code == 422 and missing.json()["error"]["code"] == "ROUTE_UNREACHABLE"


@pytest.mark.parametrize(
    ("path", "params"),
    [
        ("search", {"keyword": " "}),
        ("reverse-geocode", dict(point, latitude=91)),
        ("reference-driving", dict(trip, coord_system="WGS84")),
        ("static-map", dict(point, zoom=19)),
    ],
)
def test_invalid_query(roles, provider, path, params):
    assert client.get(base + path, params=params, headers=roles[0]).status_code == 422
    provider[0].request.assert_not_called()


def test_timeout_redirect_malformed_response_and_recovery(roles, provider):
    connection, response = provider

    def send():
        return client.get(base + "static-map", params=dict(point, zoom=15), headers=roles[0])

    connection.request.side_effect = TimeoutError("only-in-server")
    assert send().status_code == 503
    connection.request.side_effect = None
    response.status = 302
    assert send().status_code == 503
    response.status = 200
    response.read.return_value = b'{"status":"0","info":"only-in-server"}'
    for r in (send(), client.get(base + "search?keyword=x", headers=roles[0])):
        assert r.status_code == 503 and "only-in-server" not in r.text
    response.read.return_value = b"\x89PNG\r\n\x1a\n..."
    assert send().headers["content-type"] == "image/png"


def test_maps_and_routes_reuse_provider_responses_and_expire(roles, provider, monkeypatch):
    from app.integrations.amap import cache

    moment = [100.0]
    monkeypatch.setattr(cache, "monotonic", lambda: moment[0])
    connection, response = provider
    response.read.return_value = b"\x89PNG\r\n\x1a\n..."
    for _ in range(2):
        assert (
            client.get(base + "static-map", params=dict(point, zoom=15), headers=roles[0]).status_code
            == 200
        )
    assert connection.request.call_count == 1
    moment[0] += 301
    assert (
        client.get(base + "static-map", params=dict(point, zoom=15), headers=roles[0]).status_code == 200
    )
    assert connection.request.call_count == 2
    monkeypatch.setattr(settings, "amap_web_service_key", SecretStr("rotated-test-key"))
    client.get(base + "static-map", params=dict(point, zoom=15), headers=roles[0])
    assert connection.request.call_count == 3
    response.read.return_value = json.dumps(
        {
            "status": "1",
            "route": {
                "paths": [
                    {
                        "distance": "1200",
                        "cost": {"duration": "300"},
                        "steps": [{"polyline": "117.1,39.1;117.108,39.1"}],
                    }
                ]
            },
        }
    ).encode()
    for _ in range(2):
        assert client.get(base + "reference-driving", params=trip, headers=roles[0]).status_code == 200
    assert connection.request.call_count == 4
    moment[0] += 31
    client.get(base + "reference-driving", params=trip, headers=roles[0])
    assert connection.request.call_count == 5
