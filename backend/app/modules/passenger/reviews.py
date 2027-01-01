"""B07: a single review per completed ride, with a private driver projection."""

from datetime import timedelta
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.auth.schemas import Role
from app.modules.auth.service import IdentityService, Principal, utcnow
from app.modules.driver.models import DriverProfile
from app.modules.intelligent.models import CityScenario, RouteQuote
from app.modules.order.models import OutboxEvent, RequestDedup, RideOrder
from app.modules.order.policies import payload_digest
from app.modules.order.read import aware, owned, pk
from app.modules.order.schemas import OrderStatus
from app.modules.order.service import conflict, lock

from .models import Review
from .schemas import DriverReview, DriverReviews, ReviewInput, ReviewQuery, ReviewReceipt


def _mean(total: int | Decimal, count: int) -> Decimal:
    return (Decimal(total) / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _submit(db: Session, user: Principal, order_id: str, body: ReviewInput, key: str) -> ReviewReceipt:
    # Claim the key before business locks, as in D03. A failed command
    # rolls the claim back together with the review and the driver score.
    scope = {"account_scope": str(user.account.id), "action": "review.submit", "request_key": key}
    digest = payload_digest({"order_id": order_id, "body": body.model_dump()})
    record = RequestDedup(
        **scope, payload_digest=digest, status="PROCESSING", expires_at=utcnow() + timedelta(days=7)
    )
    saved = None
    try:
        db.add(record)
        db.flush()
    except IntegrityError:
        db.rollback()
        saved = db.scalar(select(RequestDedup).filter_by(**scope).with_for_update())
        if saved is None:
            raise

    account = IdentityService.require_active(db, user).account
    if account.role != Role.PASSENGER:
        raise BusinessError(403, "FORBIDDEN", "仅乘客可提交评价")
    if saved and saved.payload_digest != digest:
        raise BusinessError(409, "IDEMPOTENCY_CONFLICT", "同一请求键不能用于不同订单或评价内容")

    target = pk(db, order_id)
    snapshot = owned(db, account, db.get(RideOrder, target))
    if saved:
        if saved.status != "COMPLETED":
            raise BusinessError(409, "REQUEST_IN_PROGRESS", "请稍后重试原评价请求")
        return ReviewReceipt.model_validate(saved.result_json["data"])
    if snapshot.status != OrderStatus.COMPLETED or snapshot.driver_id is None:
        raise conflict(snapshot, "只能评价已完成的行程")

    driver = lock(db, DriverProfile, snapshot.driver_id)
    order = owned(db, account, lock(db, RideOrder, target))
    if not driver or order.driver_id != driver.id or order.status != OrderStatus.COMPLETED:
        raise conflict(order)
    if db.scalar(select(Review.id).filter_by(order_id=target).with_for_update()) is not None:
        raise BusinessError(409, "REVIEW_ALREADY_EXISTS", "该行程已评价，不能重复提交")

    now = utcnow()
    row = Review(
        order_id=target,
        passenger_id=account.id,
        driver_id=driver.id,
        score=body.score,
        content=body.content,
        created_at=now,
    )
    db.add(row)
    db.flush()
    # A locking read sees other reviews committed while we waited for the driver
    # even if auth previously established an InnoDB repeatable-read snapshot.
    scene_orders = (
        select(RideOrder.id)
        .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
        .where(RouteQuote.network_id.in_(select(CityScenario.network_id)))
    )
    total, count = db.execute(
        select(func.sum(Review.score), func.count(Review.id))
        .where(Review.driver_id == driver.id, ~Review.order_id.in_(scene_orders))
        .with_for_update(read=True)
    ).one()
    if not db.scalar(
        select(RideOrder.id).where(RideOrder.id == order.id, RideOrder.id.in_(scene_orders))
    ):
        driver.rating = _mean(total, count)
        driver.version += 1
    receipt = ReviewReceipt(review_id=str(row.id))
    record.status = "COMPLETED"
    record.result_json = {"status_code": 201, "data": receipt.model_dump()}
    db.add(
        OutboxEvent(
            event_key=f"order:{target}:review",
            aggregate_id=target,
            event_type="order_changed",
            payload_json={
                "order_id": order_id,
                "version": order.version,
                "status": order.status,
                "event": "REVIEW_SUBMITTED",
                "occurred_at": aware(now).isoformat(),
            },
        )
    )
    return receipt


class ReviewService:
    @staticmethod
    def submit(
        db: Session, user: Principal, order_id: str, body: ReviewInput, key: str
    ) -> ReviewReceipt:
        try:
            result = _submit(db, user, order_id, body, key)
            db.commit()
            return result
        except OperationalError as exc:
            db.rollback()
            if exc.orig.args and exc.orig.args[0] in (1205, 1213):
                raise BusinessError(409, "REQUEST_IN_PROGRESS", "请重试原评价请求") from exc
            raise
        except Exception:
            db.rollback()
            raise

    @staticmethod
    def list_for_driver(db: Session, user: Principal, query: ReviewQuery) -> DriverReviews:
        account = IdentityService.require_active(db, user).account
        if account.role != Role.DRIVER:
            raise BusinessError(403, "FORBIDDEN", "仅司机可查看本人评价")
        driver_id = db.scalar(select(DriverProfile.id).filter_by(account_id=account.id))
        if driver_id is None:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "暂无司机档案")
        scope = Review.driver_id == driver_id
        scene_orders = (
            select(RideOrder.id)
            .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
            .where(RouteQuote.network_id.in_(select(CityScenario.network_id)))
        )
        if query.mode != "ALL":
            scope = scope & (
                Review.order_id.in_(scene_orders)
                if query.mode == "SIMULATION"
                else ~Review.order_id.in_(scene_orders)
            )
        total, score_sum, latest = db.execute(
            select(func.count(Review.id), func.sum(Review.score), func.max(Review.created_at)).where(
                scope
            )
        ).one()
        rows = db.execute(
            select(Review.id, Review.score, Review.content, Review.created_at)
            .where(scope)
            .order_by(Review.created_at.desc(), Review.id.desc())
            .offset((query.page - 1) * query.page_size)
            .limit(query.page_size)
        )
        return DriverReviews(
            items=[
                DriverReview(
                    review_id=str(r.id), score=r.score, content=r.content, created_at=aware(r.created_at)
                )
                for r in rows
            ],
            page=query.page,
            page_size=query.page_size,
            total=total,
            average_score=str(_mean(score_sum, total)) if total else None,
            rating_updated_at=aware(latest),
        )
