"""Change the remaining trip only. The accepted fare rule and odometer stay locked."""

from datetime import datetime, timedelta
from decimal import Decimal
from itertools import pairwise

from sqlalchemy import select

from app.common.contracts import ContractModel, Money
from app.core.http import BusinessError
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import MapPoint
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.intelligent.eta import EtaService, HistoricalBasis
from app.modules.intelligent.models import DemoJourney, RouteQuote
from app.modules.intelligent.routing import RouteService, ground_distance
from app.modules.intelligent.schemas import EtaDTO, PlaceDTO, PointDTO, RouteDTO, SegmentType

from . import demo_journey as journey
from . import service
from .fare import FareService
from .live import road_eta
from .models import RequestDedup, RideOrder, TripSample
from .ports import PricingSnapshot
from .read import aware, effective_route, naive, owned, pk
from .schedule_rules import conflicting
from .schemas import OrderCommand


class ChangeDestination(OrderCommand):
    destination: PlaceDTO


def fresh_point(db, order, now):
    loc = db.get(DriverLocation, order.driver_id, populate_existing=True)
    if (
        not loc
        or loc.order_id != order.id
        or loc.coord_system != "GCJ02"
        or any(not -5 <= (now - t).total_seconds() <= 15 for t in (loc.collected_at, loc.received_at))
    ):
        raise service.conflict(order, "请等待车辆上传最新位置，再修改目的地")
    return PointDTO(longitude=float(loc.longitude), latitude=float(loc.latitude), coord_system="GCJ02")


def validate(order, body):
    if order.version != body.expected_version or order.status != "IN_TRIP":
        raise service.conflict(order, "仅可修改行驶中的订单，请刷新后确认")


def plan(db, order, body, *, current_destination=False):
    validate(order, body)
    start = fresh_point(db, order, service.utcnow())
    snapshot = effective_route(order, db.get(RouteQuote, order.quote_id))
    target = body.destination
    if not target.name.strip() or target.coord_system != "GCJ02":
        raise BusinessError(422, "INVALID_COORDINATE", "请选择有效的目的地")
    old = RouteDTO.model_validate(snapshot["route"])
    run = db.get(DemoJourney, order.id)
    anchor = None
    if run:
        old = RouteDTO.model_validate(run.route_json)
        offset = journey.leg_offset(order)
        # Plan ahead of a moving simulator so a slow provider cannot rewind the vehicle.
        anchor = float(min(run.target_m, run.travelled_m + 120) - offset)
        start, index = journey.locate(old, anchor)
    if old.source == "AMAP":
        if not (73 < target.longitude < 136 and 18 < target.latitude < 54):
            raise BusinessError(422, "INVALID_COORDINATE", "新目的地超出服务区域")
        db.commit()
        road = amap.driving(
            MapPoint(**start.model_dump()),
            MapPoint(**target.model_dump(exclude={"name", "node_id"})),
            avoid_congestion=True,
        )
        route = RouteDTO(
            source="AMAP",
            network_version=None,
            from_node_id=None,
            to_node_id=None,
            edge_ids=[],
            polyline=[PointDTO.model_validate(p.model_dump()) for p in road.polyline],
            distance_m=road.distance_m,
        )
        eta = road_eta(SegmentType.SERVICE, road.duration_s, aware(service.utcnow()), road.updated_at)
    else:
        version = old.network_version
        _, graph = RouteService.load(db, version)
        if run:
            # Continue along the current road to its next graph junction before turning.
            nodes = {(n.point.longitude, n.point.latitude): n.id for n in graph.nodes.values()}
            vertices = old.polyline
            junction = next(
                (
                    i
                    for i in range(index, len(vertices))
                    if (i > index or ground_distance(start, vertices[i]) < 0.1)
                    and (vertices[i].longitude, vertices[i].latitude) in nodes
                ),
                None,
            )
            if junction is None:
                raise service.conflict(order, "当前路段没有可用的转向节点")
            lengths = [ground_distance(a, b) for a, b in pairwise(vertices)]
            anchor = old.distance_m * sum(lengths[:junction]) / sum(lengths) if sum(lengths) else 0
            start = vertices[junction]
            node = nodes[(start.longitude, start.latitude)]
        else:
            node = graph.match_node(version, PlaceDTO(name="车辆位置", **start.model_dump())).node_id
        target = graph.match_node(version, target)
        route = graph.shortest_path(version, node, target.node_id)
        moment = aware(service.utcnow())
        if run:
            seconds = route.distance_m / float(journey.SPEED)
            eta = EtaDTO(
                segment_type="SERVICE",
                method="JOURNEY_SPEED",
                duration_s=seconds,
                estimated_arrival_at=moment + timedelta(seconds=seconds),
                updated_at=moment,
                model_version=None,
            )
        else:
            raw = snapshot.get("historical_basis")
            eta = EtaService.from_db(
                db, version, HistoricalBasis.model_validate(raw) if raw else None
            ).predict(route, moment, SegmentType.SERVICE)
            if not eta.estimated_arrival_at:
                raise service.conflict(order, "无法估算新行程的占用时间，请稍后重试")
    if (
        not current_destination
        and ground_distance(target, PlaceDTO.model_validate(snapshot["destination"])) < 1
    ):
        raise BusinessError(422, "INVALID_ARGUMENT", "新目的地与当前目的地相同")
    if not route.polyline:
        raise BusinessError(422, "ROUTE_UNREACHABLE", "无法规划到新目的地的路线")
    return target, route, eta, start, anchor


class DestinationEstimate(ContractModel):
    fare: Money
    arrives_at: datetime


class DestinationPreview(ContractModel):
    current: DestinationEstimate
    proposed: DestinationEstimate


def preview_destination(db, user, identity, body):
    order = owned(db, user.account, db.get(RideOrder, pk(db, identity)))
    quote = db.get(RouteQuote, order.quote_id)
    current_place = PlaceDTO.model_validate(effective_route(order, quote)["destination"])
    old = plan(
        db, order, body.model_copy(update={"destination": current_place}), current_destination=True
    )
    new = plan(db, order, body)
    # Re-read both plans against the latest order and position after external routing.
    db.commit()
    db.expire_all()
    validate(order, body)
    now = service.utcnow()
    position = fresh_point(db, order, now)
    run = db.get(DemoJourney, order.id)
    sample = db.scalar(
        select(TripSample).filter_by(order_id=order.id).order_by(TripSample.seq_no.desc()).limit(1)
    )
    if not run and (not sample or sample.quality != "VALID"):
        raise service.conflict(order, "等待有效载客里程后再试算")
    driven = run.travelled_m if run else sample.cumulative_m
    pricing = PricingSnapshot.model_validate(quote.locations_json["pricing"])
    coupon = quote.locations_json.get("promotion")

    def estimate(planned):
        _, route, eta, start, anchor = planned
        if eta.duration_s is None:
            raise service.conflict(order, "剩余行驶时间暂不可用")
        bridge = 0
        if run:
            bridge = anchor - float(driven - journey.leg_offset(order))
            if bridge < -0.1:
                raise service.conflict(order, "车辆已驶过规划起点，请重新预览")
        elif ground_distance(start, position) > 100:
            raise service.conflict(order, "车辆位置已变化，请重新预览")
        remaining_s = eta.duration_s + max(0, bridge) / float(journey.SPEED)
        distance = driven + Decimal(str(route.distance_m + max(0, bridge)))
        duration = Decimal(str(max(0, (now - order.started_at).total_seconds()) + remaining_s))
        gross = Decimal(FareService().calculate(pricing, distance, duration, Decimal(0)).total)
        discount = (
            min(gross, Decimal(coupon["discount_amount"]))
            if coupon and gross >= Decimal(coupon["min_fare"])
            else Decimal(0)
        )
        return DestinationEstimate(
            fare=format(gross - discount, ".2f"), arrives_at=aware(now) + timedelta(seconds=remaining_s)
        )

    result = DestinationPreview(current=estimate(old), proposed=estimate(new))
    until = naive(result.proposed.arrives_at)
    if conflicting(db, now, until, passenger_id=order.passenger_id, exclude=order.id) or conflicting(
        db, now, until, driver_id=order.driver_id, exclude=order.id
    ):
        raise service.conflict(order, "新路线与后续行程时间冲突")
    return result


def change_destination(db, user, identity, body, key):
    action = "order.destination"
    candidate = owned(db, user.account, db.get(RideOrder, pk(db, identity)))
    existing = db.scalar(
        select(RequestDedup.id).filter_by(
            account_scope=str(user.account.id), action=action, request_key=key
        )
    )
    prepared = None if existing else plan(db, candidate, body)
    db.commit()

    def apply():
        driver = db.get(DriverProfile, candidate.driver_id)
        service.active(db, user, [driver.account_id])
        service.lock(db, DriverProfile, driver.id)
        service.lock(db, Vehicle, candidate.vehicle_id)
        order = owned(db, user.account, service.lock(db, RideOrder, candidate.id))
        validate(order, body)
        now = service.utcnow()
        current = fresh_point(db, order, now)
        if prepared is None:
            raise service.conflict(order, "请重新确认目的地")
        target, route, eta, start, anchor = prepared
        run = db.get(DemoJourney, order.id, with_for_update=True, populate_existing=True)
        change = {"destination": target.model_dump(mode="json")}
        if run:
            old = RouteDTO.model_validate(run.route_json)
            journey.sample_locked(db, order, run, now)
            distance = float(run.travelled_m - journey.leg_offset(order))
            if anchor is None or distance > anchor + 0.1:
                raise service.conflict(order, "车辆已驶过规划起点，请重试")
            travelled, _ = journey.journey_progress(order, old, run.travelled_m)
            position, index = journey.locate(old, distance)
            _, end = journey.locate(old, anchor)
            bridge = [position, *old.polyline[index + 1 : end + 1], start]
            extra = max(0, anchor - distance)
            route = route.model_copy(
                update={
                    "polyline": [*bridge, *route.polyline],
                    "distance_m": round(extra + route.distance_m, 3),
                }
            )
            change.update(
                offset_m=float(run.travelled_m),
                travelled_path=[p.model_dump(mode="json") for p in travelled],
            )
            moving = run.target_m > run.travelled_m
            run.route_json = route.model_dump(mode="json")
            run.target_m = run.travelled_m + (Decimal(str(route.distance_m)) / 4 if moving else 0)
            run.revision += 1
            if eta.duration_s is not None:
                seconds = eta.duration_s + extra / float(journey.SPEED)
                eta = eta.model_copy(
                    update={
                        "duration_s": seconds,
                        "estimated_arrival_at": aware(now) + timedelta(seconds=seconds),
                    }
                )
        elif ground_distance(current, start) > 100:
            raise service.conflict(order, "车辆位置已变化，请重新规划")
        end_at = naive(eta.estimated_arrival_at)
        if conflicting(
            db, now, end_at, passenger_id=order.passenger_id, exclude=order.id
        ) or conflicting(db, now, end_at, driver_id=order.driver_id, exclude=order.id):
            raise service.conflict(order, "新路线与后续行程时间冲突")
        change["route"] = route.model_dump(mode="json")
        order.destination_change_json = change
        order.service_eta_json = eta.model_dump(mode="json")
        order.estimated_end_at = end_at
        order.version += 1
        service.emit(
            db,
            order,
            user.account.id,
            "DESTINATION_CHANGED",
            order.status,
            "乘客修改目的地为" + target.name,
        )
        return order

    return service.execute(db, user, action, body, key, identity, apply)
