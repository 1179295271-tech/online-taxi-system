"""Personal ride coupons use the same reservation and settlement as public promotions."""

from datetime import UTC, datetime, timedelta, timezone
from secrets import choice
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.http import BusinessError
from app.modules.auth.models import UserAccount

from .models import AuditEvent, CouponIssue, Promotion, PromotionVersion
from .schemas import CouponCenter, CouponOffer, WalletCoupon

DAILY_OFFERS = (
    CouponOffer(name="出行立减券", discount_amount="3.00", min_fare="0.00"),
    CouponOffer(name="通勤优惠券", discount_amount="5.00", min_fare="15.00"),
    CouponOffer(name="畅行满减券", discount_amount="8.00", min_fare="30.00"),
)


def daily_key(account_id, now):
    day = now.astimezone(timezone(timedelta(hours=8))).date()
    return f"daily:{account_id}:{day}"


def issued_rows():
    return (
        select(CouponIssue, Promotion, PromotionVersion)
        .join(Promotion, Promotion.id == CouponIssue.promotion_id)
        .join(PromotionVersion, PromotionVersion.promotion_id == Promotion.id)
    )


def as_coupon(issue, promotion, version):
    return WalletCoupon(
        name=promotion.name,
        discount_amount=f"{version.discount_amount:.2f}",
        min_fare=f"{version.min_fare:.2f}",
        promotion_version_id=str(version.id),
        source="ADMIN" if issue.admin_id else "DAILY",
        valid_until=version.valid_until.replace(tzinfo=UTC),
    )


def center(db, account):
    now = datetime.now(UTC)
    today = db.scalar(
        select(CouponIssue.promotion_id).where(CouponIssue.issue_key == daily_key(account.id, now))
    )
    rows = db.execute(
        issued_rows()
        .where(
            CouponIssue.account_id == account.id,
            Promotion.enabled.is_(True),
            Promotion.reserved_count == 0,
            Promotion.used_count == 0,
            PromotionVersion.valid_until > now.replace(tzinfo=None),
        )
        .order_by(PromotionVersion.valid_until, Promotion.id)
    )
    return CouponCenter(
        offers=list(DAILY_OFFERS),
        claimed_today=today is not None,
        coupons=[as_coupon(*row) for row in rows],
    )


def issue_coupon(db, account, *, admin=None, body=None, request_id=None, trace_id=None):
    now = datetime.now(UTC)
    if admin is not None:
        account = db.scalar(
            select(UserAccount)
            .filter_by(phone=body.phone, role="PASSENGER", status="ACTIVE")
            .with_for_update()
        )
        if account is None:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "未找到该手机号对应的正常乘客账户")
        key = f"admin:{admin.id}:{request_id}"
        offer = CouponOffer(
            name="平台出行券", min_fare=body.min_fare, discount_amount=body.discount_amount
        )
    else:
        key = daily_key(account.id, now)
        offer = choice(DAILY_OFFERS)
    owner = account.id

    def existing():
        row = db.execute(issued_rows().where(CouponIssue.issue_key == key)).one_or_none()
        if row is None:
            return None
        coupon = as_coupon(*row)
        if row[0].account_id != owner or (
            admin is not None
            and (coupon.min_fare != offer.min_fare or coupon.discount_amount != offer.discount_amount)
        ):
            raise BusinessError(409, "IDEMPOTENCY_CONFLICT", "本次发放请求的乘客或金额已变更")
        return coupon

    receipt = existing()
    if receipt is not None:
        return receipt
    issued_at = now.replace(tzinfo=None)
    promotion = Promotion(code=uuid4().hex, name=offer.name, total_quota=1, enabled=True)
    try:
        db.add(promotion)
        db.flush()
        version = PromotionVersion(
            promotion_id=promotion.id,
            version_no=1,
            min_fare=offer.min_fare,
            discount_amount=offer.discount_amount,
            per_user_limit=1,
            valid_from=issued_at,
            valid_until=issued_at + timedelta(days=3),
        )
        issue = CouponIssue(
            promotion_id=promotion.id,
            account_id=owner,
            admin_id=admin.id if admin else None,
            issue_key=key,
        )
        db.add_all([version, issue])
        if admin is not None:
            db.add(
                AuditEvent(
                    actor_id=admin.id,
                    object_type="PROMOTION",
                    object_id=str(promotion.id),
                    action="ISSUE",
                    change_json={
                        "account_id": str(owner),
                        "discount_amount": offer.discount_amount,
                        "min_fare": offer.min_fare,
                    },
                    reason="向指定乘客发券",
                    trace_id=trace_id,
                )
            )
        db.commit()
    except IntegrityError:
        db.rollback()
        receipt = existing()
        if receipt is None:
            raise
        return receipt
    db.refresh(version)
    return as_coupon(issue, promotion, version)
