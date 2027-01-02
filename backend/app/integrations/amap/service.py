"""高德 Web 服务。只请求固定主机，不重定向，不透传上游错误、请求 URL 或 Key。"""

import json
import socket
from datetime import UTC, datetime
from functools import wraps
from http.client import HTTPException, HTTPSConnection
from urllib.parse import urlencode

from pydantic import TypeAdapter

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.intelligent.schemas import PointDTO

from .cache import remember
from .schemas import MapAddress, MapCandidate, MapCity, MapPoint, ReferenceDriving

MAX_BYTES = 2 * 1024 * 1024


def unavailable() -> BusinessError:
    return BusinessError(503, "MAP_UNAVAILABLE", "高德服务暂不可用，请手动选点或稍后重试")


def _connect_map_socket(address, timeout, source_address=None):
    # 部分本机网络能解析 AAAA 但没有可用的 IPv6 出口。保留 IPv6 回退。
    endpoints = socket.getaddrinfo(*address, type=socket.SOCK_STREAM)
    last_error = OSError("地图服务没有可连接地址")
    for family, kind, proto, _, target in sorted(endpoints, key=lambda item: item[0] != socket.AF_INET):
        try:
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(target)
                return sock
            except BaseException:
                sock.close()
                raise
        except OSError as exc:
            last_error = exc
    raise last_error


def _fetch(path: str, **params: str) -> bytes:
    key = settings.amap_web_service_key
    if key is None or not key.get_secret_value().strip():
        raise unavailable()
    query = urlencode(dict(params, key=key.get_secret_value().strip()))
    connection = HTTPSConnection("restapi.amap.com", timeout=3)
    connection._create_connection = _connect_map_socket
    try:
        connection.request("GET", f"{path}?{query}")
        with connection.getresponse() as response:
            if response.status != 200:
                raise unavailable()
            limit = 8 * 1024 * 1024 if path == "/v3/staticmap" else MAX_BYTES
            raw = response.read(limit + 1)
            if len(raw) > limit:
                raise unavailable()
            return raw
    except (OSError, HTTPException):
        raise unavailable() from None
    finally:
        connection.close()


def _request(path: str, **params: str) -> dict:
    try:
        data = json.loads(_fetch(path, **params))
    except (ValueError, RecursionError):
        raise unavailable() from None
    if not isinstance(data, dict) or data.get("status") != "1":
        raise unavailable()
    return data


def cached(ttl, response_type):
    adapter = TypeAdapter(response_type)

    def decorate(function):
        @wraps(function)
        def call(*args, **kwargs):
            key = settings.amap_web_service_key
            if key is None or not key.get_secret_value().strip():
                raise unavailable()
            cache_key = (
                key.get_secret_value(),
                id(_fetch),
                id(HTTPSConnection),
                function.__name__,
                repr(args),
                repr(sorted(kwargs.items())),
            )
            raw = remember(cache_key, ttl, lambda: adapter.dump_json(function(*args, **kwargs)))
            return adapter.validate_json(raw)

        return call

    return decorate


def _pair(point: PointDTO) -> str:
    return f"{point.longitude:.6f},{point.latitude:.6f}"


def _point(raw: object) -> MapPoint:
    if not isinstance(raw, str):
        raise TypeError
    lng, lat = raw.split(",")
    return MapPoint(longitude=float(lng), latitude=float(lat), coord_system="GCJ02")


def _text(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    return value.strip() or None


@cached(86400, list[MapCity])
def cities() -> list[MapCity]:
    data = _request("/v3/config/district", keywords="中国", subdistrict="2", extensions="base")
    countries = data.get("districts")
    if not countries or not isinstance(countries, list) or not isinstance(countries[0], dict):
        raise unavailable()
    results = []
    for province in countries[0].get("districts") or []:
        if not isinstance(province, dict) or not (area := _text(province.get("name"))):
            continue
        entries = [province] if area.endswith(("市", "特别行政区")) else province.get("districts")
        for entry in entries or []:
            if not isinstance(entry, dict):
                continue
            name, code = _text(entry.get("name")), _text(entry.get("adcode"))
            if not name or not code:
                continue
            try:
                point = _point(entry.get("center"))
            except (ValueError, TypeError):
                continue
            results.append(MapCity(**point.model_dump(), name=name, province=area, adcode=code))
    if not results:
        raise unavailable()
    return results


@cached(60, list[MapCandidate])
def search(keyword: str, region: str) -> list[MapCandidate]:
    if not keyword.strip():
        raise BusinessError(422, "INVALID_ARGUMENT", "请输入地点名称")
    params = {"keywords": keyword.strip(), "page_size": "10"}
    if region.strip():
        params.update(region=region.strip(), city_limit="false")
    pois = _request("/v5/place/text", **params).get("pois")
    if not isinstance(pois, list):
        raise unavailable()
    results = []
    for item in pois[:10]:
        if not isinstance(item, dict) or not (name := _text(item.get("name"))):
            continue
        try:
            point = _point(item.get("location"))
        except (ValueError, TypeError):
            continue
        parts = [_text(item.get(field)) for field in ("pname", "cityname", "adname", "address")]
        address = "".join(dict.fromkeys(part for part in parts if part))
        results.append(
            MapCandidate(**point.model_dump(), name=name[:100], address=address or None, source="AMAP")
        )
    if pois and not results:
        raise unavailable()
    return results


@cached(60, MapAddress)
def reverse(point: PointDTO) -> MapAddress:
    # 浏览器坐标必须经转换成功后才能进入 GCJ02 页面。地址缺失不改变坐标。
    if point.coord_system == "WGS84":
        result = _request("/v3/assistant/coordinate/convert", locations=_pair(point), coordsys="gps")
        try:
            point = _point(result.get("locations"))
        except (ValueError, TypeError):
            raise unavailable() from None
    data = _request("/v3/geocode/regeo", location=_pair(point), extensions="base")
    address = data.get("regeocode")
    if not isinstance(address, dict):
        raise unavailable()
    return MapAddress(
        **point.model_dump(), address=_text(address.get("formatted_address")), source="AMAP"
    )


@cached(10, MapPoint)
def convert(point: PointDTO) -> MapPoint:
    if point.coord_system == "GCJ02":
        return MapPoint(**point.model_dump())
    data = _request("/v3/assistant/coordinate/convert", locations=_pair(point), coordsys="gps")
    try:
        return _point(data.get("locations"))
    except (TypeError, ValueError):
        raise unavailable() from None


@cached(30, ReferenceDriving)
def driving(
    origin: MapPoint, destination: MapPoint, *, avoid_congestion: bool = False
) -> ReferenceDriving:
    data = _request(
        "/v5/direction/driving",
        origin=_pair(origin),
        destination=_pair(destination),
        **({"strategy": "33"} if avoid_congestion else {}),
        show_fields="cost,polyline",
    )
    try:
        paths = data["route"]["paths"]
        if paths == []:
            raise BusinessError(422, "ROUTE_UNREACHABLE", "高德未找到参考路线，请调整选点")
        path = paths[0]
        points = []
        for step in path["steps"]:
            raw = step["polyline"]
            if not isinstance(raw, str):
                raise TypeError
            for pair in raw.split(";"):
                point = _point(pair)
                if not points or point != points[-1]:
                    points.append(point)
        return ReferenceDriving(
            source="AMAP",
            polyline=points,
            distance_m=float(path["distance"]),
            duration_s=float(path["cost"]["duration"]),
            updated_at=datetime.now(UTC),
        )
    except (KeyError, IndexError, TypeError, ValueError, OverflowError):
        raise unavailable() from None


def static_map(center: MapPoint, zoom: int, width: int = 640, height: int = 400) -> tuple[bytes, str]:
    key = settings.amap_web_service_key
    if key is None or not key.get_secret_value().strip():
        raise unavailable()

    def load():
        image = _fetch(
            "/v3/staticmap", location=_pair(center), zoom=str(zoom), size=f"{width}*{height}", scale="2"
        )
        if not image.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
            raise unavailable()
        return image

    image = remember(
        (
            key.get_secret_value(),
            id(_fetch),
            id(HTTPSConnection),
            "image",
            _pair(center),
            zoom,
            width,
            height,
        ),
        300,
        load,
    )
    return image, "image/png" if image.startswith(b"\x89PNG") else "image/jpeg"
