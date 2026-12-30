"""D06 deterministic dispatch and repeatable timed transitions.

Snapshot references first, then sorted accounts -> driver -> vehicle -> order -> offers.
No process-local mutex: SQL locks, state/version CAS and unique pending slots arbitrate.
"""

from collections.abc import Callable
from datetime import datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.admin.models import VehicleType
from app.modules.auth.models import UserAccount
from app.modules.auth.schemas import Role
from app.modules.auth.service import IdentityService, Principal, utcnow
from app.modules.driver.models import DriverLocation, DriverProfile, QualificationSubmission, Vehicle
from app.modules.driver.service import driver_eligibility

from . import promotions
from .models import DispatchOffer, RideOrder
from .policies import OrderEvent, transition
from .ports import EligibilityRequest
from .read import aware, naive, pk
from .schedule_rules import conflicting
from .schemas import OrderDTO, RejectOfferRequest
from .service import conflict, emit, execute, lock

WAITING = ("DISPATCHING", "OFFERED")


def locked_context(
    db: Session, order_id: int, driver_id: int | None = None, principal: Principal | None = None
):
    snapshot = db.get(RideOrder, order_id)
    if snapshot is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "订单不存在")
    refs = snapshot.passenger_id, snapshot.driver_id, snapshot.vehicle_id
    pending = list(db.scalars(select(DispatchOffer).filter_by(order_id=order_id, status="PENDING")))
    pending_ids = sorted(item.id for item in pending)
    if len(pending) > 1:
        raise conflict(snapshot, "指派关系不一致，请核查")
    if pending:
        if driver_id is not None and driver_id != pending[0].driver_id:
            raise conflict(snapshot)
        driver_id = pending[0].driver_id
    account_id = (
        db.scalar(select(DriverProfile.account_id).filter_by(id=driver_id)) if driver_id else None
    )
    accounts = [refs[0]] + ([account_id] if account_id else [])
    if principal:
        accounts.append(principal.account.id)
    for identity in sorted(set(accounts)):
        lock(db, UserAccount, identity)
    if principal:
        IdentityService.require_active(db, principal)
    driver = lock(db, DriverProfile, driver_id) if driver_id else None
    vehicle = (
        lock(db, Vehicle, driver.active_vehicle_id) if driver and driver.active_vehicle_id else None
    )
    order = lock(db, RideOrder, order_id)
    if refs != (order.passenger_id, order.driver_id, order.vehicle_id):
        raise conflict(order)
    offers = list(
        db.scalars(
            select(DispatchOffer)
            .filter_by(order_id=order_id, status="PENDING")
            .order_by(DispatchOffer.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    )
    if [item.id for item in offers] != pending_ids:
        raise conflict(order)
    return order, driver, vehicle, offers[0] if offers else None


def advance(
    db: Session,
    order: RideOrder,
    event: OrderEvent,
    reason: str,
    now: datetime,
    actor_id: int | None = None,
) -> None:
    before = order.status
    target = transition(before, event)
    version = order.version
    changed = db.execute(
        update(RideOrder)
        .where(RideOrder.id == order.id, RideOrder.version == version, RideOrder.status == before)
        .values(status=target, version=version + 1)
        .execution_options(synchronize_session=False)
    )
    if changed.rowcount != 1:
        raise conflict(order)
    db.refresh(order)
    if target == "CANCELLED" and order.promotion_version_id is not None:
        promotions.locked_reservation(db, order).release(event.value, now)
    emit(db, order, actor_id, event.value, before, reason, occurred_at=now)


def close_offer(
    offer: DispatchOffer, driver: DriverProfile | None, status: str, reason: str, now: datetime
) -> None:
    offer.status, offer.responded_at, offer.response_reason = status, now, reason
    if driver is not None and driver.pending_offer_id == offer.id:
        driver.pending_offer_id = None
        driver.version += 1


def reject(
    db: Session, principal: Principal, offer_id: str, body: RejectOfferRequest, key: str
) -> OrderDTO:
    if principal.account.role != Role.DRIVER:
        raise BusinessError(403, "FORBIDDEN", "仅被指派司机可拒单")

    def operation():
        candidate = db.get(DispatchOffer, pk(db, offer_id))
        driver = db.get(DriverProfile, candidate.driver_id) if candidate else None
        if driver is None or driver.account_id != principal.account.id:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "指派不存在")
        order, driver, _, offer = locked_context(db, candidate.order_id, candidate.driver_id, principal)
        if (
            offer is None
            or str(offer.id) != offer_id
            or order.status != "OFFERED"
            or driver.pending_offer_id != offer.id
        ):
            raise conflict(order, "指派已失效，请刷新")
        now = utcnow()
        if now >= order.accept_deadline:
            close_offer(offer, driver, "CANCELLED", "最终接单期限已到", now)
            order.cancel_reason = "超过最终接单期限仍无人接单"
            advance(
                db, order, OrderEvent.ACCEPT_DEADLINE, order.cancel_reason, now, principal.account.id
            )
        else:
            timed_out = now >= offer.deadline
            close_offer(offer, driver, "TIMEOUT" if timed_out else "REJECTED", body.reason, now)
            advance(
                db,
                order,
                OrderEvent.OFFER_TIMEOUT if timed_out else OrderEvent.REJECT,
                body.reason,
                now,
                principal.account.id,
            )
        return order

    return execute(db, principal, "offer.reject", body, key, offer_id, operation)


def timed_transition(
    db: Session, order_id: int, now: datetime, *, clock: Callable[[], datetime] | None = None
) -> str | None:
    try:
        order, driver, _, offer = locked_context(db, order_id)
        now = clock() if clock else now
        if order.status == "SCHEDULED" and order.dispatch_at <= now:
            advance(db, order, OrderEvent.TRIGGER, "预约已到出发前15分钟，开始派单", now)
            result = "TRIGGER"
        elif order.status in WAITING and order.accept_deadline <= now:
            if offer:
                close_offer(offer, driver, "CANCELLED", "最终接单期限已到", now)
            order.cancel_reason = "超过最终接单期限仍无人接单"
            advance(db, order, OrderEvent.ACCEPT_DEADLINE, order.cancel_reason, now)
            result = "ACCEPT_DEADLINE"
        elif order.status == "OFFERED" and offer and offer.deadline <= now:
            close_offer(offer, driver, "TIMEOUT", "司机30秒内未应答", now)
            advance(db, order, OrderEvent.OFFER_TIMEOUT, "司机应答超时，重新派单", now)
            result = "OFFER_TIMEOUT"
        else:
            result = None
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def eligible(
    db: Session, order: RideOrder, driver: DriverProfile, vehicle: Vehicle | None, now: datetime
) -> bool:
    account = db.get(UserAccount, driver.account_id)
    passenger = db.get(UserAccount, order.passenger_id)
    kind = db.get(
        VehicleType, order.vehicle_type_id, populate_existing=True, with_for_update={"read": True}
    )
    if (
        account.status != "ACTIVE"
        or account.identity_status != "APPROVED"
        or passenger.status != "ACTIVE"
        or vehicle is None
        or vehicle.driver_id != driver.id
        or kind is None
        or not kind.enabled
    ):
        return False
    for material in ("IDENTITY", "DRIVING", "VEHICLE"):
        query = select(QualificationSubmission).where(
            QualificationSubmission.account_id == account.id,
            QualificationSubmission.material_type == material,
        )
        if material == "VEHICLE":
            query = query.where(QualificationSubmission.vehicle_id == vehicle.id)
        latest = db.scalar(
            query.order_by(QualificationSubmission.version_no.desc(), QualificationSubmission.id.desc())
            .limit(1)
            .with_for_update(read=True)
        )
        if latest and latest.status != "APPROVED":
            return False
    result = driver_eligibility.validate_locked(
        db,
        EligibilityRequest(
            driver_id=str(driver.id),
            vehicle_type_id=str(order.vehicle_type_id),
            interval_start=aware(order.appointment_at or now),
            interval_end=aware(max(now, order.estimated_end_at)),
        ),
    )
    if not result.eligible:
        return False
    location = db.get(DriverLocation, driver.id, populate_existing=True)
    if location is None or not 0 <= (now - location.collected_at).total_seconds() <= 15:
        return False
    if not 0 <= (now - location.received_at).total_seconds() <= 15:
        return False
    if settings.app_env == "production" and location.source != "REAL":
        return False
    if location.coord_system != "GCJ02":
        return False
    return not conflicting(
        db,
        order.appointment_at or now,
        max(now, order.estimated_end_at),
        driver_id=driver.id,
        exclude=order.id,
    )


def propose(
    db: Session,
    order_id: int,
    driver_id: int,
    now: datetime,
    *,
    clock: Callable[[], datetime] | None = None,
) -> bool:
    try:
        order, driver, vehicle, pending = locked_context(db, order_id, driver_id)
        now = clock() if clock else now
        if order.status != "DISPATCHING" or order.accept_deadline <= now or pending or driver is None:
            db.rollback()
            return False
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
        if excluded is not None or not eligible(db, order, driver, vehicle, now):
            db.rollback()
            return False
        # A dispatch cycle lasts until accept/cancel; refusals remain excluded in this cycle.
        sequence = (
            db.scalar(select(func.max(DispatchOffer.round_no)).filter_by(order_id=order.id)) or 0
        ) + 1
        offer = DispatchOffer(
            order_id=order.id,
            driver_id=driver.id,
            round_no=sequence,
            status="PENDING",
            deadline=min(now + timedelta(seconds=30), order.accept_deadline),
            algorithm_version="D06_FIRST_ELIGIBLE_V1",
            cost_json={
                "strategy": "DRIVER_ID_ASC",
                "vehicle_id": str(vehicle.id),
                "location_collected_at": aware(
                    db.get(DriverLocation, driver.id).collected_at
                ).isoformat(),
            },
            created_at=now,
        )
        db.add(offer)
        db.flush()
        driver.pending_offer_id = offer.id
        driver.version += 1
        advance(db, order, OrderEvent.OFFER, "确定性策略指派合格司机，等待30秒应答", now)
        db.commit()
        return True
    except Exception:
        db.rollback()
        raise


def scan(
    db: Session, *, clock: Callable[[], datetime] = utcnow, limit: int = 100, dispatch: bool = True
) -> list[dict]:
    """Each phase rechecks authority. Multiple workers/repeated scans are safe."""
    if not 1 <= limit <= 1000:
        raise ValueError("limit must be between 1 and 1000")

    def current_time() -> datetime:
        moment = clock()
        return naive(moment) if moment.tzinfo is not None else moment

    now = current_time()
    outcomes = []
    for phase in ("SCHEDULED", "WAITING"):
        condition = (
            (RideOrder.status == "SCHEDULED") & (RideOrder.dispatch_at <= now)
            if phase == "SCHEDULED"
            else (
                RideOrder.status.in_(WAITING)
                & (
                    (RideOrder.accept_deadline <= now)
                    | RideOrder.id.in_(
                        select(DispatchOffer.order_id).where(
                            DispatchOffer.status == "PENDING", DispatchOffer.deadline <= now
                        )
                    )
                )
            )
        )
        ids = list(
            db.scalars(
                select(RideOrder.id)
                .where(condition)
                .order_by(RideOrder.accept_deadline, RideOrder.id)
                .limit(limit)
            )
        )
        db.commit()
        for identity in ids:
            try:
                event = timed_transition(db, identity, now, clock=current_time)
                if event:
                    outcomes.append({"order_id": str(identity), "event": event})
            except OperationalError as exc:
                db.rollback()
                if not exc.orig.args or exc.orig.args[0] not in (1205, 1213):
                    raise
                outcomes.append({"order_id": str(identity), "event": "RETRY"})
            except (BusinessError, IntegrityError):
                db.rollback()
                outcomes.append({"order_id": str(identity), "event": "RETRY"})
    if dispatch:
        orders = list(
            db.scalars(
                select(RideOrder.id)
                .where(RideOrder.status == "DISPATCHING", RideOrder.accept_deadline > now)
                .order_by(RideOrder.accept_deadline, RideOrder.id)
                .limit(limit)
            )
        )
        drivers = list(
            db.scalars(
                select(DriverProfile.id)
                .where(
                    DriverProfile.online.is_(True),
                    DriverProfile.busy_order_id.is_(None),
                    DriverProfile.pending_offer_id.is_(None),
                )
                .order_by(DriverProfile.id)
                .limit(1000)
            )
        )
        db.commit()
        for order_id in orders:
            for driver_id in drivers:
                try:
                    if propose(db, order_id, driver_id, now, clock=current_time):
                        outcomes.append({"order_id": str(order_id), "event": "OFFER"})
                        break
                except OperationalError as exc:
                    db.rollback()
                    if not exc.orig.args or exc.orig.args[0] not in (1205, 1213):
                        raise
                except (BusinessError, IntegrityError):
                    db.rollback()
    return outcomes
