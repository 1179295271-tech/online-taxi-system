"""Authorized live guidance. Provider I/O never runs inside a write transaction."""

from datetime import UTC, datetime, timedelta
from itertools import pairwise
from math import cos, radians
from typing import Literal

from pydantic import AwareDatetime, Field
from sqlalchemy import select

from app.common.contracts import ContractModel, Identifier
from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import MapPoint
from app.modules.driver.models import DriverLocation
from app.modules.intelligent.models import DemoJourney, RouteQuote
from app.modules.intelligent.schemas import EtaDTO, PointDTO, RouteDTO, SegmentType

from .models import RideOrder, TripSample
from .read import aware, effective_route, owned, pk


class LiveGuidance(ContractModel):
    order_id: Identifier
    order_version: int
    status: str
    stage: Literal["PICKUP", "SERVICE"] | None
    position: PointDTO | None
    position_at: AwareDatetime | None
    position_source: Literal["REAL", "SIMULATED"] | None
    stale: bool
    route: RouteDTO | None
    eta: EtaDTO | None
    delivery_eta: EtaDTO | None = None
    travelled_paths: list[list[PointDTO]] = Field(default_factory=list)
    deviation_m: float | None
    message: str


def observed_paths(db, order_id):
    rows = db.execute(
        select(
            TripSample.longitude,
            TripSample.latitude,
            TripSample.quality,
            TripSample.source,
            TripSample.coord_system,
        )
        .where(TripSample.order_id == order_id)
        .order_by(TripSample.seq_no)
    )
    paths = []
    current = []
    for lon, lat, quality, source, coords in rows:
        if quality != "VALID" or source != "REAL" or coords != "GCJ02":
            if len(current) > 1:
                paths.append(current)
            current = []
            continue
        point = PointDTO(longitude=float(lon), latitude=float(lat), coord_system=coords)
        if not current or current[-1] != point:
            current.append(point)
    if len(current) > 1:
        paths.append(current)
    return paths


def distance_to_route(point, points):
    if len(points) < 2:
        return None
    factor = 111195
    scale = cos(radians(point.latitude))
    best = float("inf")
    for a, b in pairwise(points):
        ax, ay = (a.longitude - point.longitude) * factor * scale, (a.latitude - point.latitude) * factor
        bx, by = (b.longitude - point.longitude) * factor * scale, (b.latitude - point.latitude) * factor
        dx, dy = bx - ax, by - ay
        t = max(0, min(1, -(ax * dx + ay * dy) / (dx * dx + dy * dy))) if dx or dy else 0
        best = min(best, ((ax + t * dx) ** 2 + (ay + t * dy) ** 2) ** 0.5)
    return round(best, 1)


def road_eta(segment: SegmentType, duration: float, departure: datetime, updated: datetime) -> EtaDTO:
    return EtaDTO(
        segment_type=segment,
        duration_s=duration,
        estimated_arrival_at=departure + timedelta(seconds=duration),
        method="AMAP",
        model_version=None,
        updated_at=updated,
    )


def demo_estimate(result, legs, speed, departure):
    """Price and geometry stay locked. Refresh the road pace per leg via the 30 s provider cache."""
    elapsed = 0.0
    traffic = True
    updated = result.position_at
    for segment, route, metres in legs:
        duration = metres / speed
        if metres > 0:
            try:
                if not settings.amap_web_service_key or len(route.polyline) < 2:
                    raise amap.unavailable()
                road = amap.driving(
                    MapPoint(**route.polyline[0].model_dump()),
                    MapPoint(**route.polyline[-1].model_dump()),
                    avoid_congestion=True,
                )
                if road.distance_m <= 0 or road.duration_s <= 0:
                    raise amap.unavailable()
                duration = max(duration, metres * road.duration_s / road.distance_m)
                updated = min(updated, road.updated_at)
            except BusinessError:
                traffic = False
        elapsed += duration
        estimate = EtaDTO(
            segment_type=segment,
            duration_s=elapsed,
            estimated_arrival_at=departure + timedelta(seconds=elapsed),
            method="JOURNEY_TRAFFIC" if traffic else "JOURNEY_SPEED",
            model_version=None,
            updated_at=updated,
        )
        if segment == result.stage:
            result.eta = estimate
        if segment == "SERVICE":
            result.delivery_eta = estimate


def guidance_order(db, user, identity, scenario_id):
    if scenario_id is not None:
        from .demo_journey import context

        _, order, _ = context(db, user, scenario_id, identity, control=True)
        return order
    return owned(db, user.account, db.get(RideOrder, pk(db, identity), populate_existing=True))


def guidance(db, user, identity, scenario_id=None):
    order = guidance_order(db, user, identity, scenario_id)
    snapshot = effective_route(order, db.get(RouteQuote, order.quote_id))
    stage = (
        "PICKUP"
        if order.status in ("ACCEPTED", "ARRIVED")
        else "SERVICE"
        if order.status == "IN_TRIP"
        else None
    )
    location = db.get(DriverLocation, order.driver_id) if order.driver_id else None
    valid = (
        stage is not None
        and location is not None
        and location.order_id == order.id
        and location.coord_system == "GCJ02"
    )
    position = (
        PointDTO(
            longitude=float(location.longitude), latitude=float(location.latitude), coord_system="GCJ02"
        )
        if valid
        else None
    )
    position_at = aware(location.collected_at) if valid else None
    now = datetime.now(UTC)
    stale = (
        not position_at
        or (now - position_at).total_seconds() > 15
        or position_at > now + timedelta(seconds=5)
        or (valid and (now - aware(location.received_at)).total_seconds() > 15)
    )
    result = LiveGuidance(
        order_id=identity,
        order_version=order.version,
        status=order.status,
        stage=stage,
        position=position,
        position_at=position_at,
        position_source=location.source if valid else None,
        stale=stale,
        route=None,
        eta=None,
        deviation_m=None,
        message="行程未开始或已结束"
        if stage is None
        else "等待司机上传最新位置"
        if stale
        else "正在规划道路路线",
    )
    target = PointDTO.model_validate(
        {
            k: snapshot["origin" if stage == "PICKUP" else "destination"][k]
            for k in ("longitude", "latitude", "coord_system")
        }
    )
    destination = PointDTO.model_validate(
        {k: snapshot["destination"][k] for k in ("longitude", "latitude", "coord_system")}
    )
    if stage == "SERVICE" and position:
        result.deviation_m = distance_to_route(
            position, RouteDTO.model_validate(snapshot["route"]).polyline
        )
    demo = db.get(DemoJourney, order.id) if settings.app_env != "production" else None
    if demo and stage is not None and result.position_source == "SIMULATED":
        from .demo_journey import SPEED, journey_progress

        full_route = RouteDTO.model_validate(demo.route_json)
        travelled, remaining = journey_progress(order, full_route, demo.travelled_m)
        result.travelled_paths = [travelled] if travelled else []
        legs = []
        if stale:
            result.message = "位置采样已中断，等待最新行程位置"
        else:
            result.route = remaining
            if result.status != "ARRIVED":
                legs.append((stage, full_route, remaining.distance_m))
            if stage == "PICKUP":
                onward = RouteDTO.model_validate(snapshot["route"])
                legs.append(("SERVICE", onward, onward.distance_m))
            result.message = (
                "已到上车点，按现在上车估算"
                if result.status == "ARRIVED"
                else "已到目的地，等待司机确认送达"
                if stage == "SERVICE" and remaining.distance_m < 0.01
                else "车辆正在行驶"
                if demo.target_m > demo.travelled_m
                else "车辆已停靠，按现在继续行驶估算"
            )
        db.commit()
        if legs:
            demo_estimate(result, legs, float(SPEED), now)
        return check_current(db, user, identity, result, scenario_id)
    if stage == "SERVICE" and not demo:
        result.travelled_paths = observed_paths(db, order.id)
    # Release the authentication/read transaction before provider network calls.
    db.commit()
    if stage is None or stale:
        return result
    if target.coord_system != "GCJ02":
        result.message = "目标坐标与高德坐标系不一致，无法生成实时路线"
        return result
    if not settings.amap_web_service_key:
        result.message = "地图服务未配置，暂无法计算实时接驾/剩余路线"
        return result
    try:
        real = result.position_source == "REAL"
        arrived = result.status == "ARRIVED"
        start = target if arrived else position
        end = destination if arrived else target
        if end.coord_system != "GCJ02":
            raise amap.unavailable()
        driving = amap.driving(
            MapPoint(**start.model_dump()), MapPoint(**end.model_dump()), avoid_congestion=real
        )
        if not arrived:
            result.route = RouteDTO(
                source="AMAP",
                network_version=None,
                from_node_id=None,
                to_node_id=None,
                edge_ids=[],
                polyline=[PointDTO.model_validate(point.model_dump()) for point in driving.polyline],
                distance_m=driving.distance_m,
            )
            result.eta = road_eta(SegmentType(stage), driving.duration_s, now, driving.updated_at)
        if real:
            if result.status == "ACCEPTED" and destination.coord_system == "GCJ02":
                try:
                    onward = amap.driving(
                        MapPoint(**target.model_dump()),
                        MapPoint(**destination.model_dump()),
                        avoid_congestion=True,
                    )
                except BusinessError:
                    pass  # The independently available pickup ETA remains useful.
                else:
                    result.delivery_eta = road_eta(
                        SegmentType.SERVICE,
                        driving.duration_s + onward.duration_s,
                        now,
                        min(driving.updated_at, onward.updated_at),
                    )
            elif arrived or stage == "SERVICE":
                result.delivery_eta = road_eta(
                    SegmentType.SERVICE, driving.duration_s, now, driving.updated_at
                )
        result.message = ("模拟位置 · " if result.position_source == "SIMULATED" else "") + (
            "司机已到达上车点"
            if arrived
            else "司机预计到达上车点"
            if stage == "PICKUP"
            else "按当前位置更新预计送达"
        )
        if result.deviation_m is not None and result.deviation_m > 200:
            result.message += "；当前位置偏离原路线，已重新规划，请核对行程"
    except BusinessError:
        result.message = "实时道路路线暂不可用，保留原行程；请稍后刷新"
    return check_current(db, user, identity, result, scenario_id)


def check_current(db, user, identity, result, scenario_id):
    # A cancellation/end during the external request invalidates this response.
    db.expire_all()
    latest = guidance_order(db, user, identity, scenario_id)
    if latest.version != result.order_version:
        result.route = result.eta = result.delivery_eta = None
        result.travelled_paths = []
        result.position = result.position_at = result.position_source = None
        result.stale = True
        result.deviation_m = None
        result.stage = None
        result.status = latest.status
        result.order_version = latest.version
        result.message = "订单状态已更新，请刷新行程"
    elif result.position_at and (datetime.now(UTC) - result.position_at).total_seconds() > 15:
        result.stale = True
        result.route = result.eta = result.delivery_eta = None
        result.message = "司机位置已过期，等待最新位置"
    return result
