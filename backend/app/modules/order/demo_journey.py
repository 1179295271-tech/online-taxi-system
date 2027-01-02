"""Owner-scoped simulator. Uses real wall time and D04 observation/billing rules."""

import logging
import secrets
from datetime import timedelta
from decimal import Decimal
from itertools import pairwise

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import MapPoint
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.auth.service import IdentityService, Principal, utcnow
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.intelligent.city import scene
from app.modules.intelligent.city_schemas import JourneyDTO
from app.modules.intelligent.models import CityScenario, DemoJourney, RouteQuote
from app.modules.intelligent.routing import RouteService, ground_distance
from app.modules.intelligent.schemas import PlaceDTO, PointDTO, RouteDTO

from . import service, trip
from .models import OutboxEvent, RideOrder, TripSample
from .observation import trip_observations
from .policies import OrderEvent
from .read import aware, order_dto, pk
from .schemas import PositionDTO

SPEED = Decimal(12)


def enabled():
    if settings.app_env == "production":
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "演示功能未开放")


def context(db, user, scenario_id, order_id, *, control=False):
    enabled()
    order = db.get(RideOrder, pk(db, order_id))
    if scenario_id is None:
        if user.account.role != "DRIVER":
            raise BusinessError(403, "FORBIDDEN", "仅接单司机可运行本单")
        driver = db.get(DriverProfile, order.driver_id) if order and order.driver_id else None
        if driver is None or driver.account_id != user.account.id:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "履约订单不存在")
        quote = db.get(RouteQuote, order.quote_id)
        if db.scalar(select(CityScenario.id).where(CityScenario.network_id == quote.network_id)):
            raise service.conflict(order, "请从原模拟场景继续")
        run = db.get(DemoJourney, order.id)
        if not run and (order.status != "ACCEPTED" or driver.busy_order_id != order.id):
            raise service.conflict(order, "仅在接单后、确认到达前可切换模拟运行")
        return None, order, {"driver_id": driver.id, "account_id": driver.account_id, "simulated": False}
    row = scene(db, scenario_id, user)
    if order is None or db.get(RouteQuote, order.quote_id).network_id != row.network_id:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "场景订单不存在")
    entry = next((d for d in row.fleet_json if d["driver_id"] == order.driver_id), None)
    if entry is None:
        raise BusinessError(409, "DEMO_DRIVER_REQUIRED", "请先由场景司机接单")
    if control and not (
        user.account.role == "DRIVER"
        and any(e["account_id"] == user.account.id for e in row.fleet_json)
        and (entry["account_id"] == user.account.id or entry["simulated"])
    ):
        raise BusinessError(403, "FORBIDDEN", "仅履约司机可推进模拟行程，乘客只能查看")
    return row, order, entry


def locate(route, distance):
    """Interpolate by physical arc length, scaled to the locked road distance."""
    points = route.polyline
    lengths = [ground_distance(a, b) for a, b in pairwise(points)]
    total = sum(lengths)
    fraction = min(1, max(0, float(distance) / route.distance_m)) if route.distance_m else 1
    remaining = total * fraction
    for index, length in enumerate(lengths):
        if remaining <= length or index == len(lengths) - 1:
            ratio = min(1, remaining / length) if length else 1
            a, b = points[index], points[index + 1]
            return PointDTO(
                longitude=round(a.longitude + (b.longitude - a.longitude) * ratio, 7),
                latitude=round(a.latitude + (b.latitude - a.latitude) * ratio, 7),
                coord_system="GCJ02",
            ), index
        remaining -= length
    return PointDTO.model_validate(points[-1].model_dump()), max(0, len(points) - 2)


def route_progress(route, distance):
    position, index = locate(route, distance)
    travelled = [*route.polyline[: index + 1], position] if distance > 0 else []
    return travelled, route.model_copy(
        update={
            "polyline": [position, *route.polyline[index + 1 :]],
            "distance_m": max(0, route.distance_m - float(distance)),
        }
    )


def leg_offset(order):
    return Decimal(str((order.destination_change_json or {}).get("offset_m", 0)))


def journey_progress(order, route, cumulative):
    previous = (order.destination_change_json or {}).get("travelled_path", [])
    travelled, remaining = route_progress(route, cumulative - leg_offset(order))
    return [*(PointDTO.model_validate(p) for p in previous), *travelled], remaining


def sample_locked(db, order, run, now):
    """Caller holds accounts -> driver -> vehicle -> order -> run locks."""
    if order.status not in ("ACCEPTED", "ARRIVED", "IN_TRIP"):
        return
    route = RouteDTO.model_validate(run.route_json)
    elapsed = max(0, (now - run.updated_at).total_seconds())
    if run.phase == "SERVICE" and elapsed > 25:
        # Never interpolate missing history across a stopped worker.
        run.target_m = run.travelled_m
    advance = min(SPEED * Decimal(str(elapsed)), max(Decimal(0), run.target_m - run.travelled_m))
    run.travelled_m = min(
        leg_offset(order) + Decimal(str(route.distance_m)), run.travelled_m + advance
    ).quantize(Decimal("0.001"))
    position, _ = locate(route, run.travelled_m - leg_offset(order))
    location = db.get(DriverLocation, order.driver_id, populate_existing=True)
    previous = (
        db.scalar(
            select(TripSample)
            .where(TripSample.order_id == order.id)
            .order_by(TripSample.seq_no.desc())
            .limit(1)
        )
        if run.phase == "SERVICE"
        else None
    )
    if location and location.collected_at >= now and not (run.phase == "SERVICE" and previous is None):
        return
    if run.phase == "SERVICE" and order.status == "IN_TRIP":
        trip_observations.record(
            db,
            str(order.id),
            str(order.driver_id),
            previous.seq_no + 1 if previous else 0,
            PositionDTO(
                **position.model_dump(),
                source="SIMULATED",
                collected_at=aware(now),
                received_at=aware(now),
            ),
            trusted_cumulative_m=run.travelled_m,
        )
    if location is None:
        location = DriverLocation(driver_id=order.driver_id)
        db.add(location)
    location.order_id = order.id
    location.longitude, location.latitude = position.longitude, position.latitude
    location.coord_system, location.source = "GCJ02", "SIMULATED"
    location.collected_at = location.received_at = now
    run.updated_at = now
    db.add(
        OutboxEvent(
            event_key=f"demo-position:{order.id}:{run.phase}:{now.isoformat()}",
            aggregate_id=order.id,
            event_type="driver_position",
            payload_json={
                "order_id": str(order.id),
                "version": order.version,
                "collected_at": aware(now).isoformat(),
            },
        )
    )
    db.flush()


def read(db, user, scenario_id, order_id):
    _, order, _ = context(db, user, scenario_id, order_id)
    run = db.get(DemoJourney, order.id)
    route = RouteDTO.model_validate(run.route_json) if run else None
    moving = bool(run and run.target_m > run.travelled_m and order.status in ("ACCEPTED", "IN_TRIP"))
    message = "先准备接驾路线，再逐步推进。"
    if run:
        message = "车辆正在前往本段目标；到达后手动继续下一步。" if moving else "已停靠，可讲解后继续。"
        if (utcnow() - run.updated_at).total_seconds() > 15 and order.status in (
            "ACCEPTED",
            "ARRIVED",
            "IN_TRIP",
        ):
            message = "演示采样已中断，请检查本地订单扫描任务；不要直接结束缺失观测的行程。"
        if order.billing_status == "REVIEW_REQUIRED":
            message = "观测待核查：" + (order.billing_review_reason or "请联系平台处理")
        if order.status in ("WAIT_PAYMENT", "COMPLETED", "CANCELLED"):
            message = "行程已结束；待支付请进入订单详情，支付后可评价并查看结算。"
    return JourneyDTO(
        order=order_dto(db, order, viewer=user.account),
        revision=run.revision if run else 0,
        phase=run.phase if run else None,
        route=route,
        travelled_path=journey_progress(order, route, run.travelled_m)[0] if run else [],
        travelled_m=float(run.travelled_m) if run else 0,
        target_m=float(run.target_m) if run else 0,
        total_m=float(leg_offset(order)) + route.distance_m if route else 0,
        moving=moving,
        updated_at=aware(run.updated_at) if run else None,
        message=message,
    )


def lock_context(db, user, order_id, entry):
    candidate = db.get(RideOrder, int(order_id))
    service.active(db, user, [candidate.passenger_id, entry["account_id"]])
    driver = service.lock(db, DriverProfile, entry["driver_id"])
    service.lock(db, Vehicle, driver.active_vehicle_id)
    order = service.lock(db, RideOrder, int(order_id))
    if order.driver_id != driver.id or driver.busy_order_id != order.id:
        raise service.conflict(order)
    return order


def command(db, user, scenario_id, body, key):
    _, order, entry = context(db, user, scenario_id, body.order_id, control=True)
    prepared_route = None
    if body.action == "PREPARE" and not db.get(DemoJourney, order.id):
        if order.status != "ACCEPTED":
            raise service.conflict(order)
        location = db.get(DriverLocation, order.driver_id)
        quote = db.get(RouteQuote, order.quote_id)
        if not location or location.coord_system != "GCJ02":
            raise BusinessError(409, "LOCATION_REQUIRED", "请先在司机工作台更新位置，再准备接驾路线")
        origin = PointDTO(
            longitude=float(location.longitude), latitude=float(location.latitude), coord_system="GCJ02"
        )
        target = PointDTO.model_validate(
            {k: quote.locations_json["origin"][k] for k in ("longitude", "latitude", "coord_system")}
        )
        booked_route = quote.locations_json["route"]
        if origin == target:
            prepared_route = RouteDTO(
                source=booked_route["source"],
                network_version=booked_route.get("network_version"),
                from_node_id=booked_route.get("from_node_id"),
                to_node_id=booked_route.get("from_node_id"),
                edge_ids=[],
                polyline=[origin, target],
                distance_m=0,
            )
        elif booked_route["source"] == "AMAP":
            db.commit()
            road = amap.driving(MapPoint(**origin.model_dump()), MapPoint(**target.model_dump()))
            prepared_route = RouteDTO(
                source="AMAP",
                network_version=None,
                from_node_id=None,
                to_node_id=None,
                edge_ids=[],
                polyline=[PointDTO.model_validate(p.model_dump()) for p in road.polyline],
                distance_m=road.distance_m,
            )
        else:
            version = booked_route["network_version"]
            _, graph = RouteService.load(db, version)
            source = graph.match_node(version, PlaceDTO(name="司机位置", **origin.model_dump()))
            prepared_route = graph.shortest_path(version, source.node_id, str(quote.from_node_id))
    if body.action in ("PREPARE", "MOVE", "PAUSE"):

        def operation():
            current = lock_context(db, user, body.order_id, entry)
            if current.version != body.expected_version or current.status not in ("ACCEPTED", "IN_TRIP"):
                raise service.conflict(current)
            run = db.get(DemoJourney, current.id, with_for_update=True, populate_existing=True)
            if (run.revision if run else 0) != body.expected_revision:
                raise service.conflict(current, "演示步骤已变化，请刷新")
            now = utcnow()
            if body.action == "PREPARE":
                if current.status != "ACCEPTED" or run or prepared_route is None:
                    raise service.conflict(current, "接驾已经准备，请刷新后继续")
                run = DemoJourney(
                    order_id=current.id,
                    scenario_id=scenario_id,
                    phase="PICKUP",
                    route_json=prepared_route.model_dump(mode="json"),
                    travelled_m=0,
                    target_m=0,
                    revision=1,
                    updated_at=now,
                )
                db.add(run)
                if scenario_id is None:
                    current.version += 1
                    service.emit(
                        db,
                        current,
                        user.account.id,
                        "DRIVER_SIMULATION",
                        current.status,
                        "司机选择按模拟位置运行本单",
                        occurred_at=now,
                    )
                sample_locked(db, current, run, now)
            else:
                if run is None:
                    raise service.conflict(current, "请先准备接驾路线")
                sample_locked(db, current, run, now)
                if body.action == "MOVE" and run.target_m > run.travelled_m:
                    raise service.conflict(current, "本段仍在行驶，请等待到达或先暂停")
                leg_length = Decimal(str(run.route_json["distance_m"]))
                total = leg_offset(current) + leg_length
                run.target_m = (
                    run.travelled_m
                    if body.action == "PAUSE"
                    else min(
                        total, run.travelled_m + (leg_length / 4 if run.phase == "SERVICE" else total)
                    )
                )
                run.updated_at = now
                run.revision += 1
            return current

        service.execute(db, user, "demo." + body.action.lower(), body, key, body.order_id, operation)
    else:
        account = db.get(UserAccount, entry["account_id"])
        session = None
        principal = user
        if entry["simulated"]:
            session = AuthSession(
                account_id=account.id,
                token_digest=secrets.token_hex(32),
                session_version=account.session_version,
                expires_at=utcnow() + timedelta(minutes=2),
            )
            db.add(session)
            db.commit()
            principal = Principal(account, session)

        def before(db, current, now):
            # The owner is the passenger account already locked by trip.command.
            IdentityService.require_active(db, user)
            run = db.get(DemoJourney, current.id, with_for_update=True, populate_existing=True)
            if run is None or run.revision != body.expected_revision:
                raise service.conflict(current, "演示步骤已变化，请刷新")
            sample_locked(db, current, run, now)
            if body.action in ("ARRIVE", "START") and run.travelled_m < Decimal(
                str(run.route_json["distance_m"])
            ):
                raise service.conflict(current, "车辆尚未走完整段路线，请先推进模拟行驶")
            if body.action == "END":
                if run.phase != "SERVICE" or run.target_m > run.travelled_m:
                    raise service.conflict(current, "请先暂停载客行驶，再生成账单")
                if run.travelled_m == 0 and run.route_json["distance_m"] > 0:
                    raise service.conflict(current, "尚未开始载客行驶")

        def after(db, current, now):
            run = db.get(DemoJourney, current.id, with_for_update=True)
            run.revision += 1
            if body.action == "START":
                route = db.get(RouteQuote, current.quote_id).locations_json["route"]
                run.phase, run.route_json = "SERVICE", route
                run.travelled_m = run.target_m = Decimal(0)
                run.updated_at = now
                # A new observation after START is required; pickup is never billed.
                sample_locked(db, current, run, now)

        try:
            event = {"ARRIVE": OrderEvent.ARRIVE, "START": OrderEvent.START, "END": OrderEvent.END}[
                body.action
            ]
            trip.command(
                db, principal, body.order_id, body, key, event, before_locked=before, after_locked=after
            )
        finally:
            db.rollback()
            stored = db.get(AuthSession, session.id) if session else None
            if stored:
                stored.revoked_at = utcnow()
                db.commit()
    return read(db, user, scenario_id, body.order_id)


def scan(db):
    if settings.app_env == "production":
        return
    ids = list(
        db.scalars(
            select(DemoJourney.order_id)
            .join(RideOrder, RideOrder.id == DemoJourney.order_id)
            .where(RideOrder.status.in_(("ACCEPTED", "ARRIVED", "IN_TRIP")))
            .limit(100)
        )
    )
    db.commit()
    for identity in ids:
        try:
            db.expire_all()
            if db.get_bind().dialect.name == "sqlite":
                # SQLite ignores FOR UPDATE. Acquire its writer reservation BEFORE
                # taking the observation snapshot; HTTP commands claim a dedup row
                # before their own snapshot and therefore serialize with this one.
                db.connection().exec_driver_sql("BEGIN IMMEDIATE")
            candidate = db.get(RideOrder, identity, populate_existing=True)
            driver = db.get(DriverProfile, candidate.driver_id)
            for account_id in sorted({candidate.passenger_id, driver.account_id}):
                service.lock(db, UserAccount, account_id)
            driver = service.lock(db, DriverProfile, driver.id)
            service.lock(db, Vehicle, driver.active_vehicle_id)
            current = service.lock(db, RideOrder, identity)
            run = db.get(DemoJourney, identity, with_for_update=True, populate_existing=True)
            if driver.busy_order_id == identity:
                sample_locked(db, current, run, utcnow())
            db.commit()
        except BusinessError:
            db.rollback()
        except IntegrityError as exc:
            db.rollback()
            if not any(
                name in str(exc.orig)
                for name in ("uq_trip_sample", "trip_sample.order_id, trip_sample.seq_no", "event_key")
            ):
                raise
            logging.getLogger(__name__).warning("Demo sample snapshot changed; retrying next cycle")
        except OperationalError as exc:
            db.rollback()
            if not (
                exc.orig.args and exc.orig.args[0] in (1205, 1213)
            ) and "database is locked" not in str(exc.orig):
                raise
            logging.getLogger(__name__).warning("Demo database busy; retrying next cycle")
