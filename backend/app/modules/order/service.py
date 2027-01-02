"""D03 commands own commit/rollback, including authentication's existing autobegin.

Lock order: dedup claim -> sorted accounts -> driver -> vehicle -> order.
Relationship changes abort the entire transaction; callers retry with the original key.
"""

from collections.abc import Callable
from datetime import datetime, timedelta
from uuid import uuid4

from pydantic import BaseModel
from sqlalchemy import case, select, tuple_, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.admin.models import VehicleType
from app.modules.admin.service import PricingRuleUnavailable, rule_catalog
from app.modules.auth.models import UserAccount
from app.modules.auth.schemas import Role
from app.modules.auth.service import IdentityService, Principal, utcnow
from app.modules.driver.models import DriverLocation, DriverProfile, QualificationSubmission, Vehicle
from app.modules.driver.service import driver_eligibility
from app.modules.intelligent.models import CityScenario, RouteQuote

from . import promotions
from .models import DispatchOffer, OrderStatusLog, OutboxEvent, RequestDedup, RideOrder
from .policies import OrderEvent, StatePolicyError, payload_digest, transition
from .ports import EligibilityRequest
from .read import aware, naive, order_dto, owned, pk
from .schedule_rules import conflicting
from .schemas import (
    AcceptOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    OrderDTO,
    OrderStatus,
)


def conflict(order: RideOrder, message: str = "订单状态已变化，请刷新后重试") -> BusinessError:
    return BusinessError(
        409,
        "STATE_CONFLICT",
        message,
        {
            "order_id": str(order.id),
            "status": order.status,
            "version": order.version,
        },
    )


def lock(db: Session, model, identity):
    return db.get(model, identity, populate_existing=True, with_for_update=True)


def active(db: Session, principal: Principal, account_ids: list[int]) -> None:
    for account_id in sorted(set(account_ids + [principal.account.id])):
        lock(db, UserAccount, account_id)
    IdentityService.require_active(db, principal)


def _event_rows(
    order: RideOrder,
    actor_id: int | None,
    event: str,
    before: str | None,
    reason: str,
    moment: datetime,
) -> tuple[dict, dict]:
    key = f"order:{order.id}:{order.version}:{event}"
    return (
        {
            "order_id": order.id,
            "from_status": before,
            "to_status": order.status,
            "actor_id": actor_id,
            "event_key": key,
            "reason": reason,
            "occurred_at": moment,
        },
        {
            "event_key": key,
            "aggregate_id": order.id,
            "event_type": "order_changed",
            "payload_json": {
                "order_id": str(order.id),
                "version": order.version,
                "status": order.status,
                "event": event,
                "occurred_at": aware(moment).isoformat(),
            },
        },
    )


def emit(
    db: Session,
    order: RideOrder,
    actor_id: int | None,
    event: str,
    before: str | None,
    reason: str,
    *,
    occurred_at: datetime | None = None,
) -> None:
    log, notification = _event_rows(order, actor_id, event, before, reason, occurred_at or utcnow())
    db.add(OrderStatusLog(**log))
    db.add(OutboxEvent(**notification))
    db.flush()


def issue_offers(
    db: Session, verified: list[tuple[RideOrder, DriverProfile, int, dict]], now: datetime
) -> list[dict]:
    """D09 winners already locked and rechecked. A failed CAS rolls back the entire batch."""
    if not verified:
        return []
    event = OrderEvent.OFFER
    target = transition(OrderStatus.DISPATCHING, event)
    offers = [
        {
            "order_id": order.id,
            "driver_id": driver.id,
            "round_no": seq,
            "status": "PENDING",
            "deadline": min(now + timedelta(seconds=30), order.accept_deadline),
            "algorithm_version": audit["strategy"],
            "cost_json": audit,
            "created_at": now,
        }
        for order, driver, seq, audit in verified
    ]
    # MySQL has no INSERT ... RETURNING. Read back the unique pending slots
    # within this transaction; never assume auto-increment values are consecutive.
    conn = db.connection()
    conn.execute(DispatchOffer.__table__.insert(), offers)
    pending = dict(
        conn.execute(
            select(DispatchOffer.driver_id, DispatchOffer.id).where(
                DispatchOffer.pending_order_id.in_([o.id for o, _, _, _ in verified])
            )
        )
        .tuples()
        .all()
    )
    if set(pending) != {d.id for _, d, _, _ in verified}:
        raise conflict(verified[0][0])
    orders = RideOrder.__table__
    changed = conn.execute(
        orders.update()
        .where(
            tuple_(orders.c.id, orders.c.version).in_([(o.id, o.version) for o, _, _, _ in verified]),
            orders.c.status == "DISPATCHING",
            orders.c.driver_id.is_(None),
            orders.c.accept_deadline > now,
        )
        .values(status=target, version=orders.c.version + 1)
    )
    if changed.rowcount != len(offers):
        raise conflict(verified[0][0])
    drivers = DriverProfile.__table__
    claimed = conn.execute(
        drivers.update()
        .where(
            tuple_(drivers.c.id, drivers.c.version).in_([(d.id, d.version) for _, d, _, _ in verified]),
            drivers.c.busy_order_id.is_(None),
            drivers.c.pending_offer_id.is_(None),
        )
        .values(pending_offer_id=case(pending, value=drivers.c.id), version=drivers.c.version + 1)
    )
    if claimed.rowcount != len(offers):
        raise conflict(verified[0][0])
    outcomes, logs, notifications = [], [], []
    for order, driver, _, _ in verified:
        # Synchronize the identity map without emitting unguarded ORM updates.
        set_committed_value(order, "status", target)
        set_committed_value(order, "version", order.version + 1)
        set_committed_value(driver, "pending_offer_id", pending[driver.id])
        set_committed_value(driver, "version", driver.version + 1)
        log, notification = _event_rows(
            order,
            None,
            event.value,
            OrderStatus.DISPATCHING,
            "加权匈牙利指派合格司机，等待应答",
            now,
        )
        logs.append(log)
        notifications.append(notification)
        outcomes.append({"order_id": str(order.id), "event": event.value})
    conn.execute(OrderStatusLog.__table__.insert(), logs)
    conn.execute(OutboxEvent.__table__.insert(), notifications)
    return outcomes


def execute(
    db: Session,
    principal: Principal,
    action: str,
    command: BaseModel,
    key: str,
    target: str | None,
    operation: Callable[[], RideOrder],
) -> OrderDTO:
    """Unique insert arbitrates before any business locks; errors roll everything back."""
    payload = command.model_dump(mode="json")
    # Preserve existing request digests for pre-upgrade commands and absent optional fields.
    for field in ("pickup_note", "boarding_code"):
        if payload.get(field) is None:
            payload.pop(field, None)
    digest = payload_digest({"order_id": target, "body": payload})
    scope = {"account_scope": str(principal.account.id), "action": action, "request_key": key}
    try:
        # No nested begin: the auth dependency already queried using this Session.
        try:
            record = RequestDedup(
                **scope,
                payload_digest=digest,
                status="PROCESSING",
                expires_at=utcnow() + timedelta(days=7),
            )
            db.add(record)
            db.flush()
        except IntegrityError:
            # Only authentication reads precede the claim. Roll back the failed insert
            # before locking the winner; this also clears a stale MySQL read snapshot.
            db.rollback()
            record = db.scalar(
                select(RequestDedup)
                .filter_by(**scope)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
            if record is None:
                raise
            IdentityService.require_active(db, principal)
            if record.payload_digest != digest:
                raise BusinessError(409, "IDEMPOTENCY_CONFLICT", "同一请求键不能用于不同内容")
            if record.status != "COMPLETED":
                raise BusinessError(409, "REQUEST_IN_PROGRESS", "请求处理中，请使用原请求键重试")
            result = OrderDTO.model_validate(record.result_json["data"])
            db.commit()
            return result
        order = operation()
        db.flush()
        result = order_dto(db, order, viewer=principal.account)
        record.status = "COMPLETED"
        record.result_json = {
            "status_code": 201 if action == "order.create" else 200,
            "data": result.model_dump(mode="json"),
        }
        db.commit()
        return result
    except IntegrityError as exc:
        db.rollback()
        raise BusinessError(409, "OCCUPANCY_CONFLICT", "订单或司机已被占用，请刷新后重试") from exc
    except OperationalError as exc:
        db.rollback()
        if exc.orig.args and exc.orig.args[0] in (1205, 1213):
            raise BusinessError(409, "REQUEST_IN_PROGRESS", "并发命令冲突，请使用原请求键重试") from exc
        raise
    except Exception:
        db.rollback()
        raise


def create(db: Session, principal: Principal, command: CreateOrderRequest, key: str) -> OrderDTO:
    if principal.account.role != Role.PASSENGER:
        raise BusinessError(403, "FORBIDDEN", "仅乘客可创建订单")

    def operation():
        active(db, principal, [])
        quote = db.get(RouteQuote, pk(db, command.quote_id), populate_existing=True)
        if quote is None or quote.account_id != principal.account.id:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "报价不存在")
        now = utcnow()

        def changed(reason):
            return BusinessError(
                409,
                "QUOTE_CHANGED",
                "报价已变化，请重新报价并确认",
                {
                    "quote_id": str(quote.id),
                    "reason": reason,
                    "replacement_quote": None,
                },
            )

        if quote.expires_at <= now:
            raise changed("EXPIRED")
        appointment = naive(command.appointment_at) if command.appointment_at else None
        departure = appointment or now
        if appointment is not None:
            if not now + timedelta(minutes=30) <= appointment <= now + timedelta(days=7):
                raise BusinessError(422, "INVALID_APPOINTMENT_TIME", "预约须在当前30分钟后至7天内")
            # MySQL DATETIME(3) rounds to milliseconds; compare that same precision.
            quoted_appointment = appointment
            if db.get_bind().dialect.name == "mysql":
                quoted_appointment = (appointment + timedelta(microseconds=500)).replace(
                    microsecond=((appointment.microsecond + 500) % 1000000 // 1000) * 1000
                )
            if quoted_appointment != quote.departure_at:
                raise BusinessError(
                    409,
                    "QUOTE_CHANGED",
                    "预约时刻与报价不一致，请重新报价",
                    {"quote_id": str(quote.id), "reason": "RULE_CHANGED", "replacement_quote": None},
                )
            appointment = quote.departure_at
            departure = appointment
        elif abs((quote.departure_at - now).total_seconds()) > 120:
            raise BusinessError(422, "INVALID_ARGUMENT", "即时单须使用当前时刻附近的报价")
        snapshot = quote.locations_json
        if snapshot.get("synthetic") and settings.app_env == "production":
            raise BusinessError(503, "ROUTE_UNAVAILABLE", "生产环境不能使用教学模拟报价")
        kind = db.get(VehicleType, int(snapshot["vehicle_type_id"]), populate_existing=True)
        if kind is None or not kind.enabled:
            raise changed("RULE_CHANGED")
        try:
            pricing = rule_catalog.pricing_at(db, str(kind.id), aware(departure))
        except PricingRuleUnavailable:
            raise changed("RULE_CHANGED") from None
        if (
            pricing.id != str(quote.pricing_rule_id)
            or pricing.model_dump(mode="json") != snapshot["pricing"]
        ):
            raise changed("RULE_CHANGED")
        occupied = db.scalar(
            select(RideOrder.id)
            .where(RideOrder.active_passenger_id == principal.account.id)
            .with_for_update()
        )
        if appointment is None and occupied is not None:
            previous = db.get(RideOrder, occupied)
            previous_quote = db.get(RouteQuote, previous.quote_id)
            previous_scene = db.scalar(
                select(CityScenario.id).where(CityScenario.network_id == previous_quote.network_id)
            )
            from .modes import simulated_order_ids

            is_simulated = (
                db.scalar(
                    select(RideOrder.id).where(
                        RideOrder.id == occupied, RideOrder.id.in_(simulated_order_ids())
                    )
                )
                is not None
            )
            raise BusinessError(
                409,
                "ACTIVE_ORDER_EXISTS",
                "请先处理未结束或待支付的即时订单",
                {
                    "order_id": str(occupied),
                    "mode": "SIMULATION" if is_simulated else "REAL",
                    "scenario_id": previous_scene,
                },
            )
        estimated_end = departure + timedelta(seconds=float(quote.duration_s))
        if conflicting(db, departure, estimated_end, passenger_id=principal.account.id):
            raise BusinessError(409, "RESERVATION_CONFLICT", "与本人未结束订单及前后10分钟缓冲区间冲突")
        if ((snapshot.get("route") or {}).get("network_version") or "").startswith("paired-"):
            from app.modules.intelligent.experience_fleet import position_order
            from app.modules.intelligent.schemas import PointDTO

            row = db.scalar(
                select(CityScenario).where(CityScenario.network_id == quote.network_id).with_for_update()
            )
            if row is None or row.owner_id != principal.account.id or settings.app_env != "development":
                raise changed("RULE_CHANGED")
            origin = PointDTO(
                **{key: snapshot["origin"][key] for key in ("longitude", "latitude", "coord_system")}
            )
            position_order(
                db, row, origin, snapshot.get("driver_pickup") or snapshot["route"]["polyline"][0]
            )
        order = RideOrder(
            pickup_note=(command.pickup_note or "").strip() or None,
            order_no="R" + uuid4().hex[:30],
            passenger_id=principal.account.id,
            vehicle_type_id=kind.id,
            quote_id=quote.id,
            pricing_rule_id=quote.pricing_rule_id,
            promotion_version_id=quote.promotion_version_id,
            order_type=command.type,
            status=OrderStatus.SCHEDULED if appointment else OrderStatus.DISPATCHING,
            appointment_at=appointment,
            dispatch_at=appointment - timedelta(minutes=15) if appointment else now,
            accept_deadline=appointment + timedelta(minutes=10)
            if appointment
            else now + timedelta(minutes=5),
            estimated_end_at=estimated_end,
            version=1,
            created_at=now,
        )
        db.add(order)
        db.flush()
        if order.promotion_version_id is not None:
            promotions.reserve(db, order, quote, now)
        emit(
            db,
            order,
            principal.account.id,
            "CREATE",
            None,
            "乘客创建预约订单" if appointment else "乘客创建即时订单",
        )
        return order

    return execute(db, principal, "order.create", command, key, None, operation)


def mutate(
    db: Session,
    principal: Principal,
    order_id: str,
    command: AcceptOrderRequest | CancelOrderRequest,
    key: str,
    *,
    accepting: bool,
) -> OrderDTO:
    role = principal.account.role
    if role not in ((Role.DRIVER,) if accepting else (Role.PASSENGER, Role.ADMIN)):
        raise BusinessError(403, "FORBIDDEN", "当前角色没有操作权限")

    def operation():
        # Read only the dependency IDs before locks. Recheck after locking the order.
        candidate = db.get(RideOrder, pk(db, order_id))
        if candidate is None:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "订单不存在")
        passenger_id, old_driver, old_vehicle, before = (
            candidate.passenger_id,
            candidate.driver_id,
            candidate.vehicle_id,
            candidate.status,
        )
        if not accepting:
            owned(db, principal.account, candidate)
        driver_id = old_driver
        pending = db.scalars(
            select(DispatchOffer).where(
                DispatchOffer.order_id == candidate.id,
                DispatchOffer.status == "PENDING",
            )
        ).all()
        offer_ids = sorted(offer.id for offer in pending)
        if not accepting and driver_id is None and pending:
            if len(pending) != 1:
                raise conflict(candidate, "指派关系已变化，请刷新后重试")
            driver_id = pending[0].driver_id
        pair = None
        if accepting:
            driver_id = db.scalar(select(DriverProfile.id).filter_by(account_id=principal.account.id))
            if driver_id is None:
                raise BusinessError(403, "DRIVER_INELIGIBLE", "缺少司机档案")
            quote = db.get(RouteQuote, candidate.quote_id)
            city = db.scalar(select(CityScenario).where(CityScenario.network_id == quote.network_id))
            if city and city.config_json.get("paired_driver_account"):
                from app.modules.intelligent.experience_fleet import scene_for_driver

                pair = scene_for_driver(db, principal.account.id)
                if pair != city or city.owner_id != passenger_id:
                    raise BusinessError(404, "RESOURCE_NOT_FOUND", "订单不存在")
            if city and not pair and not any(d["driver_id"] == driver_id for d in city.fleet_json):
                raise BusinessError(404, "RESOURCE_NOT_FOUND", "请先加入该城市场景")
            from app.modules.driver.workspace import membership

            if not city and membership(db, principal.account.id):
                raise BusinessError(409, "SIMULATION_ACTIVE", "请先退出模拟场景，再接实际订单")
            entry = (
                next((d for d in city.fleet_json if d["driver_id"] == driver_id), None) if city else None
            )
            if (
                entry
                and candidate.status == "DISPATCHING"
                and not entry["simulated"]
                and entry.get("preference", "PLATFORM") != "HALL"
            ):
                raise BusinessError(409, "STATE_CONFLICT", "请先在司机端开启自主抢单")
        driver_account = (
            db.scalar(select(DriverProfile.account_id).filter_by(id=driver_id)) if driver_id else None
        )
        active(db, principal, [passenger_id] + ([driver_account] if driver_account else []))
        driver = lock(db, DriverProfile, driver_id) if driver_id else None
        if pair:
            from app.modules.intelligent.city import enroll_driver
            from app.modules.intelligent.experience_fleet import vehicle_for_pair

            pair = lock(db, CityScenario, pair.id)
            existing = membership(db, principal.account.id)
            if existing and existing.id != pair.id:
                raise conflict(candidate, "请先退出当前模拟场景")
            if driver.dispatch_preference == "PLATFORM" and candidate.status == "DISPATCHING":
                raise conflict(candidate, "请先开启自主抢单或兼收模式")
            if not existing:
                _, paired_vehicle, _ = vehicle_for_pair(db)
                enroll_driver(db, pair, principal, driver, paired_vehicle)
        vehicle_id = driver.active_vehicle_id if accepting or (driver and pending) else old_vehicle
        vehicle = lock(db, Vehicle, vehicle_id) if vehicle_id is not None else None
        order = lock(db, RideOrder, int(order_id))
        if (order.passenger_id, order.driver_id, order.vehicle_id, order.status) != (
            passenger_id,
            old_driver,
            old_vehicle,
            before,
        ):
            raise conflict(order)
        if order.version != command.expected_version:
            raise conflict(order)
        offers = db.scalars(
            select(DispatchOffer)
            .where(
                DispatchOffer.order_id == order.id,
                DispatchOffer.status == "PENDING",
            )
            .order_by(DispatchOffer.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).all()
        if [offer.id for offer in offers] != offer_ids:
            raise conflict(order)
        event = OrderEvent.ACCEPT if accepting else OrderEvent.CANCEL
        try:
            next_status = transition(OrderStatus(order.status), event)
        except StatePolicyError:
            raise conflict(order) from None
        now = utcnow()
        if accepting:
            from app.modules.driver.workspace import real_candidate
            from app.modules.intelligent.models import RoadNetwork
            from app.modules.intelligent.schemas import PointDTO

            from .driving_quote import VERSION

            if db.get(RoadNetwork, quote.network_id).version_tag == VERSION:
                location = db.get(
                    DriverLocation, driver.id, populate_existing=True, with_for_update=True
                )
                origin = PointDTO.model_validate(
                    {
                        k: quote.locations_json["origin"][k]
                        for k in ("longitude", "latitude", "coord_system")
                    }
                )
                if not real_candidate(location, origin, now):
                    raise conflict(order, "实际接单须在服务半径内，并上传15秒内的真实定位")
            if order.status == "DISPATCHING" and not city and driver.dispatch_preference == "PLATFORM":
                raise conflict(order, "当前仅接收平台派单，请先切换抢单或兼收模式")
            excluded = db.scalar(
                select(DispatchOffer.id)
                .where(
                    DispatchOffer.order_id == order.id,
                    DispatchOffer.driver_id == driver.id,
                    DispatchOffer.status.in_(("REJECTED", "TIMEOUT")),
                )
                .limit(1)
                .with_for_update()
            )
            if excluded is not None:
                raise conflict(order, "本轮已拒单或应答超时，不能再次接取")
            passenger = db.get(UserAccount, passenger_id)
            if passenger.status != "ACTIVE":
                raise conflict(order, "乘客账户已停用")
            IdentityService.require_identity(db, principal)
            if order.accept_deadline <= now:
                raise conflict(order, "订单已过最终接单期限")
            offer = None
            if order.status == OrderStatus.OFFERED:
                offer = next((item for item in offers if str(item.id) == command.offer_id), None)
                if (
                    offer is None
                    or len(offers) != 1
                    or offer.driver_id != driver.id
                    or driver.pending_offer_id != offer.id
                    or offer.deadline <= now
                ):
                    raise conflict(order, "指派已失效或不属于当前司机")
            elif command.offer_id is not None or offers:
                raise conflict(order, "订单没有可应答的指派")
            kind = db.get(
                VehicleType,
                order.vehicle_type_id,
                populate_existing=True,
                with_for_update={"read": True},
            )
            if kind is None or not kind.enabled:
                raise BusinessError(409, "DRIVER_INELIGIBLE", "订单车型已停用")
            for material in ("IDENTITY", "DRIVING", "VEHICLE"):
                query = select(QualificationSubmission).where(
                    QualificationSubmission.account_id == principal.account.id,
                    QualificationSubmission.material_type == material,
                )
                if material == "VEHICLE":
                    query = query.where(QualificationSubmission.vehicle_id == vehicle_id)
                latest = db.scalar(
                    query.order_by(
                        QualificationSubmission.version_no.desc(), QualificationSubmission.id.desc()
                    )
                    .limit(1)
                    .with_for_update(read=True)
                )
                if latest is not None and latest.status != "APPROVED":
                    raise BusinessError(
                        409,
                        "DRIVER_INELIGIBLE",
                        "最新司机材料尚未审核通过",
                        {"reason_codes": ["QUALIFICATION_INVALID"], "material_type": material},
                    )
            eligibility = driver_eligibility.validate_locked(
                db,
                EligibilityRequest(
                    driver_id=str(driver.id),
                    vehicle_type_id=str(order.vehicle_type_id),
                    interval_start=aware(order.appointment_at or now),
                    interval_end=aware(max(now, order.estimated_end_at)),
                ),
            )
            if city and city.config_json.get("paired_driver_account"):
                from app.modules.intelligent.experience_fleet import position_order

                pickup = PointDTO(
                    **{
                        k: quote.locations_json["origin"][k]
                        for k in ("longitude", "latitude", "coord_system")
                    }
                )
                position_order(
                    db,
                    city,
                    pickup,
                    quote.locations_json.get("driver_pickup")
                    or quote.locations_json["route"]["polyline"][0],
                )
            reasons = [
                reason
                for reason in eligibility.reason_codes
                if not (offer and reason == "PENDING_OFFER")
            ]
            if reasons or vehicle is None or vehicle.driver_id != driver.id:
                reasons = reasons or ["VEHICLE_UNAVAILABLE"]
                raise BusinessError(
                    409,
                    "DRIVER_BUSY" if "DRIVER_BUSY" in reasons else "DRIVER_INELIGIBLE",
                    "司机当前不满足接单条件",
                    {"reason_codes": reasons},
                )
            occupied = db.scalar(
                select(RideOrder.id).where(RideOrder.active_driver_id == driver.id).with_for_update()
            )
            if occupied is not None:
                raise BusinessError(409, "DRIVER_BUSY", "司机已有未结束行程")
            # Existing reservation commitments include a ten minute buffer on both ends.
            if conflicting(
                db,
                order.appointment_at or now,
                max(now, order.estimated_end_at),
                driver_id=driver.id,
                exclude=order.id,
            ):
                raise BusinessError(409, "RESERVATION_CONFLICT", "与司机预约占用区间冲突")
            order.driver_id, order.vehicle_id, order.accepted_at = driver.id, vehicle.id, now
            driver.busy_order_id = order.id
            if offer is not None:
                offer.status, offer.responded_at = "ACCEPTED", now
                offer.response_reason = "司机接受指派"
                driver.pending_offer_id = None
            driver.version += 1
            reason = "司机抢单"
        else:
            order.cancel_reason = command.reason
            if order.promotion_version_id is not None:
                promotions.locked_reservation(db, order).release("ORDER_CANCELLED", now)
            reason = command.reason
            if driver and driver.busy_order_id == order.id:
                driver.busy_order_id = None
                driver.version += 1
            if driver and driver.pending_offer_id is not None:
                offer = next((item for item in offers if item.id == driver.pending_offer_id), None)
                if offer and offer.order_id == order.id and offer.status == "PENDING":
                    offer.status, offer.responded_at = "CANCELLED", now
                    offer.response_reason = command.reason
                    driver.pending_offer_id = None
                    driver.version += 1
        # Explicit compare-and-swap supplements row locks and generated unique indexes.
        result = db.execute(
            update(RideOrder)
            .where(
                RideOrder.id == order.id,
                RideOrder.version == command.expected_version,
                RideOrder.status == before,
            )
            .values(status=next_status, version=command.expected_version + 1)
            .execution_options(synchronize_session=False)
        )
        if result.rowcount != 1:
            raise conflict(order)
        db.refresh(order)
        emit(db, order, principal.account.id, event.value, before, reason)
        return order

    return execute(
        db, principal, "order.accept" if accepting else "order.cancel", command, key, order_id, operation
    )


def accept(
    db: Session, principal: Principal, order_id: str, command: AcceptOrderRequest, key: str
) -> OrderDTO:
    return mutate(db, principal, order_id, command, key, accepting=True)


def cancel(
    db: Session, principal: Principal, order_id: str, command: CancelOrderRequest, key: str
) -> OrderDTO:
    return mutate(db, principal, order_id, command, key, accepting=False)
