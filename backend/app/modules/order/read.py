"""Authorized D03 order projections; snapshot amounts/routes stay versioned."""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.http import BusinessError, Page
from app.modules.auth.models import UserAccount
from app.modules.auth.schemas import Role
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.intelligent.models import CityScenario, DemoJourney, RouteQuote
from app.modules.order.modes import simulated_order_ids
from app.modules.passenger.models import Review
from app.modules.passenger.ratings import driver_scores

from .models import OrderStatusLog, PaymentRecord, RideOrder, TripSample
from .schemas import DriverDTO, OrderDTO, OrderStatus, OrderSummary, OrderType, PositionDTO, VehicleDTO

TRACKED_STATUSES = (OrderStatus.ACCEPTED, OrderStatus.ARRIVED, OrderStatus.IN_TRIP)

DISPLAY = dict(
    zip(
        OrderStatus,
        (
            "待预约派单",
            "等待接单",
            "等待司机应答",
            "司机已接单",
            "司机已到达",
            "行程中",
            "待支付",
            "已完成",
            "已取消",
        ),
        strict=True,
    )
)


def aware(moment: datetime | None) -> datetime | None:
    return moment.replace(tzinfo=UTC) if moment is not None and moment.tzinfo is None else moment


def naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None)


def pk(db: Session, value: str) -> int:
    limit = 2**63 - 1 if db.get_bind().dialect.name == "sqlite" else 2**64 - 1
    if not value.isascii() or not value.isdigit() or not 0 < int(value) <= limit:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "资源不存在")
    return int(value)


def owned(db: Session, account: UserAccount, order: RideOrder | None) -> RideOrder:
    allowed = order is not None and (
        account.role == Role.ADMIN
        or (account.role == Role.PASSENGER and order.passenger_id == account.id)
        or (
            account.role == Role.DRIVER
            and db.scalar(
                select(DriverProfile.id).where(
                    DriverProfile.id == order.driver_id,
                    DriverProfile.account_id == account.id,
                )
            )
            is not None
        )
    )
    if not allowed:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "订单不存在")
    return order


def effective_route(order, quote):
    snapshot = quote.locations_json
    change = order.destination_change_json
    if change:
        return {**snapshot, "destination": change["destination"], "route": change["route"]}
    return snapshot


def order_dto(db: Session, order: RideOrder, *, viewer: UserAccount | None = None) -> OrderDTO:
    quote = db.get(RouteQuote, order.quote_id)
    snapshot = effective_route(order, quote)
    driver = db.get(DriverProfile, order.driver_id) if order.driver_id is not None else None
    account = db.get(UserAccount, driver.account_id) if driver else None
    vehicle = db.get(Vehicle, order.vehicle_id) if order.vehicle_id is not None else None
    actual = None if order.actual_fare is None else format(order.actual_fare, ".2f")
    estimate = quote.fare_json["total"]
    payment = db.scalar(
        select(PaymentRecord).filter_by(order_id=order.id).order_by(PaymentRecord.id.desc()).limit(1)
    )
    reviewed = db.scalar(select(Review.id).filter_by(order_id=order.id))
    history = db.scalars(
        select(OrderStatusLog).filter_by(order_id=order.id).order_by(OrderStatusLog.id)
    ).all()
    last_sample = db.scalar(
        select(TripSample).filter_by(order_id=order.id).order_by(TripSample.seq_no.desc()).limit(1)
    )
    position = None
    if driver and order.status in TRACKED_STATUSES:
        location = db.scalar(select(DriverLocation).filter_by(driver_id=driver.id, order_id=order.id))
        if location:
            position = PositionDTO(
                longitude=float(location.longitude),
                latitude=float(location.latitude),
                coord_system=location.coord_system,
                source=location.source,
                collected_at=aware(location.collected_at),
                received_at=aware(location.received_at),
            )
    run = db.get(DemoJourney, order.id)
    driver_simulation = run is not None and run.scenario_id is None
    scenario_id = db.scalar(select(CityScenario.id).where(CityScenario.network_id == quote.network_id))
    return OrderDTO(
        boarding_code=order.boarding_code
        if viewer
        and viewer.role == Role.PASSENGER
        and viewer.id == order.passenger_id
        and order.status == "ARRIVED"
        else None,
        pickup_note=order.pickup_note
        if viewer and (viewer.id == order.passenger_id or (driver and driver.account_id == viewer.id))
        else None,
        driver_simulation=driver_simulation,
        scenario_id=scenario_id,
        id=str(order.id),
        order_no=order.order_no,
        order_type=order.order_type,
        quote_id=str(order.quote_id),
        status=order.status,
        display_status=DISPLAY[order.status],
        version=order.version,
        origin=snapshot["origin"],
        destination=snapshot["destination"],
        vehicle_type_id=str(order.vehicle_type_id),
        pricing_rule_id=str(order.pricing_rule_id),
        promotion_version_id=(
            str(order.promotion_version_id) if order.promotion_version_id is not None else None
        ),
        **{
            field: aware(getattr(order, field))
            for field in (
                "created_at",
                "appointment_at",
                "dispatch_at",
                "accept_deadline",
                "accepted_at",
                "arrived_at",
                "started_at",
                "ended_at",
                "paid_at",
                "estimated_end_at",
            )
        },
        driver=DriverDTO(
            id=str(driver.id),
            display_name=account.display_name,
            average_score=driver_scores(db, driver.id).get(driver_simulation or scenario_id is not None),
            phone_masked=account.phone[:3] + "****" + account.phone[-4:],
        )
        if driver
        else None,
        vehicle=VehicleDTO(
            id=str(vehicle.id), vehicle_type_id=str(vehicle.vehicle_type_id), plate_no=vehicle.plate_no
        )
        if vehicle
        else None,
        pickup_route=None,
        service_route=snapshot["route"],
        pickup_eta=None,
        service_eta=order.service_eta_json or snapshot["eta"],
        position=position,
        position_source=position.source if position else None,
        position_updated_at=position.collected_at if position else None,
        estimated_fare=estimate,
        estimated_fare_detail=quote.fare_json,
        actual_fare=actual,
        fare_detail=order.fare_detail_json,
        fare_difference=(
            format(Decimal(actual) - Decimal(estimate), ".2f") if actual is not None else None
        ),
        actual_distance_m=(
            float(order.actual_distance_m) if order.actual_distance_m is not None else None
        ),
        actual_duration_s=(
            float(order.actual_duration_s) if order.actual_duration_s is not None else None
        ),
        payment_status=payment.status if payment else None,
        review_status=("SUBMITTED" if reviewed else "AVAILABLE")
        if order.status == OrderStatus.COMPLETED
        else "NOT_AVAILABLE",
        cancel_reason=order.cancel_reason,
        simulated=driver_simulation
        or snapshot.get("synthetic", False)
        or bool(last_sample and last_sample.source == "SIMULATED"),
        historical_basis_version=(snapshot.get("historical_basis") or {}).get("version"),
        billing_status=order.billing_status,
        billing_review_reason=order.billing_review_reason,
        observation_source=last_sample.source if last_sample else None,
        status_history=[
            {
                "from_status": log.from_status,
                "to_status": log.to_status,
                "event": log.event_key.rsplit(":", 1)[-1],
                "actor_id": str(log.actor_id) if log.actor_id is not None else None,
                "reason": log.reason,
                "occurred_at": aware(log.occurred_at),
            }
            for log in history
        ],
    )


def get_order(db: Session, account: UserAccount, order_id: str) -> OrderDTO:
    return order_dto(db, owned(db, account, db.get(RideOrder, pk(db, order_id))), viewer=account)


def authorized_orders(
    account: UserAccount,
    *,
    status: OrderStatus | None = None,
    order_type: OrderType | None = None,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
):
    """History and export must apply the same owner and half-open time filters."""
    if from_at is not None and to_at is not None and from_at >= to_at:
        raise BusinessError(422, "INVALID_ARGUMENT", "时间区间须满足 from < to")
    if account.role == Role.DRIVER:
        owner = RideOrder.driver_id.in_(select(DriverProfile.id).filter_by(account_id=account.id))
    else:
        owner = RideOrder.passenger_id == account.id
    query = select(RideOrder).where(owner)
    if status is not None:
        query = query.where(RideOrder.status == status)
    if order_type is not None:
        query = query.where(RideOrder.order_type == order_type)
    if from_at is not None:
        query = query.where(RideOrder.created_at >= naive(from_at))
    if to_at is not None:
        query = query.where(RideOrder.created_at < naive(to_at))
    return query


def list_orders(
    db: Session,
    account: UserAccount,
    *,
    page: int = 1,
    page_size: int = 20,
    status: OrderStatus | None = None,
    order_type: OrderType | None = None,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    mode: str = "REAL",
) -> Page[OrderSummary]:
    query = authorized_orders(
        account, status=status, order_type=order_type, from_at=from_at, to_at=to_at
    )
    scene_orders = simulated_order_ids()
    if mode != "ALL":
        query = query.where(
            RideOrder.id.in_(scene_orders) if mode == "SIMULATION" else ~RideOrder.id.in_(scene_orders)
        )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(
        query.add_columns(RideOrder.id.in_(scene_orders))
        .order_by(RideOrder.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return Page[OrderSummary](
        items=[
            OrderSummary(
                is_example=is_example,
                id=str(row.id),
                order_no=row.order_no,
                status=row.status,
                version=row.version,
                actual_fare=format(row.actual_fare, ".2f") if row.actual_fare is not None else None,
            )
            for row, is_example in rows
        ],
        page=page,
        page_size=page_size,
        total=total,
    )
