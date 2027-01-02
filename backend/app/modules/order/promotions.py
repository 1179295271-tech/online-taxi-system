"""Order-side promotion lifecycle. The outer order or payment command owns the transaction."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.admin.models import CouponIssue, Promotion
from app.modules.admin.schemas import PromotionSnapshot
from app.modules.admin.service import PromotionRuleUnavailable, rule_catalog
from app.modules.intelligent.models import RouteQuote

from .models import PromotionHold, PromotionQuota, RideOrder
from .read import aware, pk


def version_for(db: Session, version_id: str) -> PromotionSnapshot:
    try:
        version_pk = pk(db, version_id)
        return rule_catalog.promotion_version(db, str(version_pk))
    except (BusinessError, PromotionRuleUnavailable):
        raise BusinessError(409, "PROMOTION_UNAVAILABLE", "所选优惠版本不存在，请重新报价") from None


def balances(
    db: Session, version: PromotionSnapshot, passenger_id: int, *, lock: bool
) -> tuple[Promotion | None, PromotionQuota | None]:
    activity_id = int(version.promotion_id)
    options = {"with_for_update": lock, "populate_existing": True}
    activity = db.get(Promotion, activity_id, **options)
    issue = db.get(CouponIssue, activity_id)
    if issue is not None and issue.account_id != passenger_id:
        raise BusinessError(409, "PROMOTION_UNAVAILABLE", "该券不属于当前乘客")
    quota = db.get(PromotionQuota, (activity_id, passenger_id), **options)
    return activity, quota


def check_offer(
    version: PromotionSnapshot,
    activity: Promotion | None,
    quota: PromotionQuota | None,
    vehicle_type: str,
    moment: datetime,
    gross: Decimal,
) -> None:
    if not activity or not activity.enabled:
        reason = "活动已停用"
    elif not version.valid_from <= moment < version.valid_until:
        reason = "不在优惠有效期内"
    elif version.vehicle_type_id not in (None, vehicle_type):
        reason = "车型不适用"
    elif gross < Decimal(version.min_fare):
        reason = "原价未达到优惠门槛"
    elif activity.reserved_count + activity.used_count >= activity.total_quota:
        reason = "活动名额已用尽"
    elif quota and quota.reserved_count + quota.used_count >= version.per_user_limit:
        reason = "已达到个人限次"
    else:
        return
    raise BusinessError(409, "PROMOTION_UNAVAILABLE", reason + "，请重新选择优惠")


def reserve(db: Session, order: RideOrder, quote: RouteQuote, now: datetime) -> None:
    version = version_for(db, str(order.promotion_version_id))
    activity, quota = balances(db, version, order.passenger_id, lock=True)
    if version.model_dump(mode="json") != quote.locations_json.get("promotion"):
        raise BusinessError(409, "PROMOTION_UNAVAILABLE", "优惠版本已变化，请重新报价")
    gross = Decimal(quote.fare_json["total"]) + Decimal(quote.fare_json["discount"])
    applicable_at = order.appointment_at or now
    check_offer(version, activity, quota, str(order.vehicle_type_id), aware(applicable_at), gross)
    if quota is None:
        quota = PromotionQuota(
            promotion_id=activity.id, account_id=order.passenger_id, reserved_count=0, used_count=0
        )
        db.add(quota)
    activity.reserved_count += 1
    quota.reserved_count += 1
    db.add(
        PromotionHold(
            order_id=order.id,
            promotion_version_id=order.promotion_version_id,
            account_id=order.passenger_id,
            status="RESERVED",
            changed_at=now,
        )
    )


@dataclass
class Reservation:
    activity: Promotion
    quota: PromotionQuota
    hold: PromotionHold

    def require_reserved(self) -> None:
        if (
            self.hold.status != "RESERVED"
            or min(self.activity.reserved_count, self.quota.reserved_count) < 1
        ):
            raise BusinessError(409, "PROMOTION_STATE_CONFLICT", "缺少可用的优惠预留，请核查")

    def release(self, reason: str, now: datetime) -> None:
        self.require_reserved()
        self.activity.reserved_count -= 1
        self.quota.reserved_count -= 1
        self.hold.status, self.hold.changed_at, self.hold.released_reason = "RELEASED", now, reason

    def consume(self, now: datetime) -> None:
        self.require_reserved()
        self.activity.reserved_count -= 1
        self.quota.reserved_count -= 1
        self.activity.used_count += 1
        self.quota.used_count += 1
        self.hold.status, self.hold.changed_at = "CONSUMED", now


def locked_reservation(db: Session, order: RideOrder) -> Reservation:
    version = version_for(db, str(order.promotion_version_id))
    activity, quota = balances(db, version, order.passenger_id, lock=True)
    hold = db.scalar(
        select(PromotionHold)
        .filter_by(order_id=order.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if (
        not activity
        or not quota
        or not hold
        or hold.account_id != order.passenger_id
        or hold.promotion_version_id != order.promotion_version_id
    ):
        raise BusinessError(409, "PROMOTION_STATE_CONFLICT", "优惠占用与订单不一致，请核查")
    return Reservation(activity, quota, hold)


def final_discount(
    db: Session, order: RideOrder, quote: RouteQuote, gross: Decimal, now: datetime
) -> Decimal:
    reservation = locked_reservation(db, order)
    reservation.require_reserved()
    snapshot = quote.locations_json.get("promotion")
    if not snapshot or snapshot["id"] != str(order.promotion_version_id):
        raise BusinessError(409, "PROMOTION_STATE_CONFLICT", "缺少订单锁定的优惠快照")
    if gross < Decimal(snapshot["min_fare"]):
        reservation.release("BELOW_THRESHOLD", now)
        return Decimal(0)
    return min(gross, Decimal(snapshot["discount_amount"]))
