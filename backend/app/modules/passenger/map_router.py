from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from app.core.dependencies import Role, require
from app.core.http import Result, error_responses, ok
from app.integrations.amap import service
from app.integrations.amap.schemas import MapAddress, MapCandidate, MapCity, MapPoint, ReferenceDriving
from app.modules.intelligent.schemas import CoordinateSystem, PointDTO

router = APIRouter(
    prefix="/map",
    tags=["共享地图"],
    dependencies=[Depends(require(Role.PASSENGER, Role.DRIVER))],
    responses=error_responses(401, 403, 422, 503),
)
Longitude = Annotated[float, Query(ge=-180, le=180, allow_inf_nan=False)]
Latitude = Annotated[float, Query(ge=-90, le=90, allow_inf_nan=False)]


@router.get("/cities", response_model=Result[list[MapCity]], summary="全国出发城市目录")
def cities(request: Request):
    return ok(request, service.cities())


@router.get("/search", response_model=Result[list[MapCandidate]], summary="高德地点检索")
def search(
    request: Request,
    keyword: Annotated[str, Query(min_length=1, max_length=80)],
    region: Annotated[str, Query(max_length=40)] = "",
):
    return ok(request, service.search(keyword, region))


@router.get("/reverse-geocode", response_model=Result[MapAddress], summary="转为 GCJ02 并获取地址")
def reverse(request: Request, longitude: Longitude, latitude: Latitude, coord_system: CoordinateSystem):
    return ok(
        request,
        service.reverse(PointDTO(longitude=longitude, latitude=latitude, coord_system=coord_system)),
    )


@router.get("/coordinates", response_model=Result[MapPoint], summary="将设备坐标转换为GCJ02，不查询地址")
def coordinates(
    request: Request, longitude: Longitude, latitude: Latitude, coord_system: CoordinateSystem
):
    return ok(
        request,
        service.convert(PointDTO(longitude=longitude, latitude=latitude, coord_system=coord_system)),
    )


@router.get(
    "/reference-driving", response_model=Result[ReferenceDriving], summary="高德参考驾车路线，不用于计价"
)
def driving(
    request: Request,
    origin_lng: Longitude,
    origin_lat: Latitude,
    destination_lng: Longitude,
    destination_lat: Latitude,
    coord_system: Literal["GCJ02"],
):
    origin = MapPoint(longitude=origin_lng, latitude=origin_lat, coord_system=coord_system)
    destination = MapPoint(
        longitude=destination_lng, latitude=destination_lat, coord_system=coord_system
    )
    return ok(request, service.driving(origin, destination))


@router.get(
    "/static-map",
    response_class=Response,
    summary="高德选点底图（支持自适应尺寸）",
    responses={
        200: {
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in ("image/png", "image/jpeg")
            }
        }
    },
)
def static_map(
    longitude: Longitude,
    latitude: Latitude,
    coord_system: Literal["GCJ02"],
    zoom: Annotated[int, Query(ge=1, le=17)],
    width: Annotated[int, Query(ge=100, le=1024)] = 640,
    height: Annotated[int, Query(ge=100, le=1024)] = 400,
):
    content, mime = service.static_map(
        MapPoint(longitude=longitude, latitude=latitude, coord_system=coord_system), zoom, width, height
    )
    return Response(content, media_type=mime, headers={"X-Content-Type-Options": "nosniff"})
