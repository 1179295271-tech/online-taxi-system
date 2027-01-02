"""D04 driver commands and one-time settlement use D03's transaction/dedup boundary."""

import secrets
from datetime import timedelta
from decimal import Decimal

from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.admin.models import VehicleType
from app.modules.auth.schemas import Role
from app.modules.auth.service import IdentityService, Principal, utcnow
from app.modules.driver.models import DriverProfile, QualificationSubmission, Vehicle
from app.modules.driver.service import driver_eligibility
from app.modules.intelligent.eta import EtaService, HistoricalBasis
from app.modules.intelligent.models import DemoJourney, RouteQuote
from app.modules.intelligent.schemas import EtaDTO, EtaMethod, RouteDTO, SegmentType

from . import promotions
from .fare import FareService
from .models import RideOrder
from .observation import trip_observations
from .policies import OrderEvent, StatePolicyError, transition
from .ports import EligibilityRequest, PricingSnapshot
from .read import aware, naive, owned, pk
from .schemas import BillingStatus, OrderCommand, OrderDTO, StartOrderRequest
from .service import active, conflict, emit, execute, lock


def command(
    db: Session,
    principal: Principal,
    order_id: str,
    body: OrderCommand,
    key: str,
    event: OrderEvent,
    *,
    before_locked=None,
    after_locked=None,
) -> OrderDTO:
    if principal.account.role != Role.DRIVER:
        raise BusinessError(403, "FORBIDDEN", "仅履约司机可执行行程命令")

    def operation():
        candidate = owned(db, principal.account, db.get(RideOrder, pk(db, order_id)))
        references = (candidate.passenger_id, candidate.driver_id, candidate.vehicle_id)
        active(db, principal, [candidate.passenger_id])
        if references[1] is None or references[2] is None:
            raise conflict(candidate, "履约绑定不完整，请核查")
        driver = lock(db, DriverProfile, references[1])
        vehicle = lock(db, Vehicle, references[2])
        order = lock(db, RideOrder, int(order_id))
        if references != (order.passenger_id, order.driver_id, order.vehicle_id):
            raise conflict(order)
        if driver is None or driver.account_id != principal.account.id:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "履约订单不存在")
        if order.version != body.expected_version:
            raise conflict(order)
        try:
            next_status = transition(order.status, event)
        except StatePolicyError:
            raise conflict(order) from None
        if driver.busy_order_id != order.id:
            raise conflict(order, "司机执行占用与订单不一致，请核查")
        now = utcnow()
        if before_locked is None and db.get(DemoJourney, order.id, with_for_update=True):
            raise conflict(order, "该单已切换模拟运行，请在司机模拟页面继续")
        if before_locked is not None:
            before_locked(db, order, now)
        previous_time = {
            OrderEvent.ARRIVE: order.accepted_at,
            OrderEvent.START: order.arrived_at,
            OrderEvent.END: order.started_at,
        }[event]
        if previous_time is None or now < previous_time:
            raise conflict(order, "行程业务时刻不一致，请核查")
        quote = db.get(RouteQuote, order.quote_id)
        before = order.status
        if event != OrderEvent.END:
            IdentityService.require_identity(db, principal)
            eligibility = driver_eligibility.validate_locked(
                db,
                EligibilityRequest(
                    driver_id=str(driver.id),
                    vehicle_type_id=str(order.vehicle_type_id),
                    interval_start=aware(now),
                    interval_end=aware(max(now, order.estimated_end_at)),
                ),
            )
            reasons = [value for value in eligibility.reason_codes if value != "DRIVER_BUSY"]
            for material in ("DRIVING", "VEHICLE"):
                query = select(QualificationSubmission).where(
                    QualificationSubmission.account_id == principal.account.id,
                    QualificationSubmission.material_type == material,
                )
                if material == "VEHICLE":
                    query = query.where(QualificationSubmission.vehicle_id == order.vehicle_id)
                latest = db.scalar(
                    query.order_by(
                        QualificationSubmission.version_no.desc(), QualificationSubmission.id.desc()
                    )
                    .limit(1)
                    .with_for_update(read=True)
                )
                if latest is not None and latest.status != "APPROVED":
                    reasons.append("QUALIFICATION_INVALID")

            kind = db.get(
                VehicleType,
                order.vehicle_type_id,
                populate_existing=True,
                with_for_update={"read": True},
            )
            if (
                reasons
                or vehicle is None
                or vehicle.driver_id != driver.id
                or driver.active_vehicle_id != vehicle.id
                or kind is None
                or not kind.enabled
            ):
                raise BusinessError(
                    409,
                    "DRIVER_INELIGIBLE",
                    "当前司机或当班车辆不满足履约条件",
                    {"reason_codes": reasons or ["VEHICLE_UNAVAILABLE"]},
                )
        reason = {
            OrderEvent.ARRIVE: "司机到达上车点",
            OrderEvent.START: "开始载客",
            OrderEvent.END: "结束载客并冻结账单",
        }[event]
        if event == OrderEvent.ARRIVE:
            order.boarding_code = f"{secrets.randbelow(10000):04d}"
            order.arrived_at = now
        elif event == OrderEvent.START:
            if not order.boarding_code or getattr(body, "boarding_code", None) != order.boarding_code:
                raise BusinessError(422, "BOARDING_CODE_INVALID", "上车码不正确，请与乘客核对")
            order.started_at = now
            order.billing_status = BillingStatus.OBSERVING
            order.billing_review_reason = None
            route = RouteDTO.model_validate(quote.locations_json["route"])
            try:
                raw = quote.locations_json.get("historical_basis")
                basis = HistoricalBasis.model_validate(raw) if raw else None
            except ValidationError:
                basis = None
            if route.source == "AMAP":
                # Retain the quoted provider estimate; never do network I/O under order locks.
                eta = EtaDTO.model_validate(quote.locations_json["eta"])
                eta = eta.model_copy(
                    update={
                        "estimated_arrival_at": aware(now) + timedelta(seconds=eta.duration_s),
                        "method": EtaMethod.AMAP,
                    }
                )
            else:
                eta = EtaService.from_db(db, route.network_version, basis).predict(
                    route, aware(now), SegmentType.SERVICE
                )
            order.service_eta_json = eta.model_dump(mode="json")
            if eta.estimated_arrival_at is not None:
                order.estimated_end_at = naive(eta.estimated_arrival_at)
        else:
            if not freeze_bill(db, order, quote, driver, now):
                next_status = order.status
                reason = f"结束请求转核查：{order.billing_review_reason}"
        changed = db.execute(
            update(RideOrder)
            .where(
                RideOrder.id == order.id,
                RideOrder.version == body.expected_version,
                RideOrder.status == before,
            )
            .values(status=next_status, version=body.expected_version + 1)
            .execution_options(synchronize_session=False)
        )
        if changed.rowcount != 1:
            raise conflict(order)
        db.refresh(order)
        if after_locked is not None:
            after_locked(db, order, now)
        # C05 records a new service baseline after START; never re-time a pickup
        # location into a service point or carry its accumulated distance forward.
        emit(
            db,
            order,
            principal.account.id,
            "BILLING_REVIEW"
            if event == OrderEvent.END and order.billing_status == BillingStatus.REVIEW_REQUIRED
            else event.value,
            before,
            reason,
        )
        return order

    return execute(db, principal, "order." + event.value.lower(), body, key, order_id, operation)


def freeze_bill(db: Session, order: RideOrder, quote: RouteQuote, driver: DriverProfile, now) -> bool:
    """D04/D08 share actual observations and immutable pricing; caller owns locks/commit."""
    totals = trip_observations.finalize(db, str(order.id), aware(now))
    if totals.quality != "VALID":
        order.billing_status = BillingStatus.REVIEW_REQUIRED
        order.billing_review_reason = totals.reason
        return False
    pricing = PricingSnapshot.model_validate(quote.locations_json["pricing"])
    if pricing.id != str(order.pricing_rule_id) or pricing.vehicle_type_id != str(order.vehicle_type_id):
        raise BusinessError(409, "PRICING_SNAPSHOT_INVALID", "锁定计价快照不一致，请核查")
    fare = FareService().calculate(pricing, totals.distance_m, totals.duration_s, Decimal(0))
    if order.promotion_version_id is not None:
        discount = promotions.final_discount(db, order, quote, Decimal(fare.total), now)
        fare = FareService().calculate(pricing, totals.distance_m, totals.duration_s, discount)
    order.ended_at = now
    order.actual_distance_m = totals.distance_m
    order.actual_duration_s = totals.duration_s
    order.actual_fare = Decimal(fare.total)
    order.fare_detail_json = fare.model_dump(mode="json")
    order.billing_status = BillingStatus.FROZEN
    order.billing_review_reason = None
    driver.busy_order_id = None
    driver.version += 1
    return True


def arrive(db: Session, principal: Principal, order_id: str, body: OrderCommand, key: str) -> OrderDTO:
    return command(db, principal, order_id, body, key, OrderEvent.ARRIVE)


def start(
    db: Session, principal: Principal, order_id: str, body: StartOrderRequest, key: str
) -> OrderDTO:
    return command(db, principal, order_id, body, key, OrderEvent.START)


def end(db: Session, principal: Principal, order_id: str, body: OrderCommand, key: str) -> OrderDTO:
    return command(db, principal, order_id, body, key, OrderEvent.END)
