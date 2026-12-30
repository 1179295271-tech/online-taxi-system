"""D05 durable intent -> provider I/O without business locks -> short settlement.

All channel retries use the persisted random provider key, independent of HTTP keys.
An external success survives local rollback and is recovered by query/notification.
"""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.admin.models import Promotion, PromotionVersion
from app.modules.auth.models import UserAccount
from app.modules.auth.schemas import Role
from app.modules.auth.service import IdentityService, Principal, utcnow
from app.modules.driver.models import DriverProfile, Vehicle

from .models import (
    OutboxEvent,
    PaymentRecord,
    PromotionHold,
    PromotionQuota,
    RequestDedup,
    RideOrder,
    SettlementEntry,
)
from .policies import OrderEvent, payload_digest, transition
from .ports import PaymentPort, TrustedPaymentResult
from .read import aware, naive, owned, pk
from .schemas import CreatePaymentRequest, FareDTO, OrderStatus, PaymentDTO, PaymentStatus
from .service import emit, lock

ACTIVE = (
    PaymentStatus.CREATED,
    PaymentStatus.PROCESSING,
    PaymentStatus.UNKNOWN,
    PaymentStatus.SUCCEEDED,
)


def dto(row: PaymentRecord) -> PaymentDTO:
    return PaymentDTO(
        id=str(row.id),
        order_id=str(row.order_id),
        provider=row.provider,
        status=row.status,
        amount=format(row.amount, ".2f"),
        provider_trade_no=row.provider_trade_no,
        payment_parameters=row.payment_parameters_json,
        confirmed_at=aware(row.confirmed_at),
        updated_at=aware(row.updated_at or row.created_at),
    )


def locked_order(
    db: Session, order_id: int, principal: Principal | None = None, *, actor_id: int | None = None
) -> RideOrder:
    candidate = db.get(RideOrder, order_id)
    if candidate is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "订单不存在")
    references = candidate.passenger_id, candidate.driver_id, candidate.vehicle_id
    driver_account = db.scalar(select(DriverProfile.account_id).filter_by(id=references[1]))
    accounts = [references[0]] + ([driver_account] if driver_account is not None else [])
    if principal:
        accounts.append(principal.account.id)
    if actor_id is not None:
        accounts.append(actor_id)
    for account_id in sorted(set(accounts)):
        lock(db, UserAccount, account_id)
    if principal:
        IdentityService.require_active(db, principal)
    if references[1] is not None:
        lock(db, DriverProfile, references[1])
    if references[2] is not None:
        lock(db, Vehicle, references[2])
    order = lock(db, RideOrder, order_id)
    if references != (order.passenger_id, order.driver_id, order.vehicle_id):
        raise BusinessError(409, "STATE_CONFLICT", "订单关系已变化，请使用原请求键重试")
    return order


def bill(order: RideOrder) -> None:
    if (
        order.status not in (OrderStatus.WAIT_PAYMENT, OrderStatus.COMPLETED)
        or order.billing_status != "FROZEN"
        or order.actual_fare is None
        or order.driver_id is None
        or order.started_at is None
        or order.ended_at is None
        or order.actual_distance_m is None
        or order.actual_duration_s is None
        or order.fare_detail_json is None
    ):
        raise BusinessError(409, "BILL_NOT_FROZEN", "订单尚无可支付的冻结账单")
    fare = FareDTO.model_validate(order.fare_detail_json)
    if Decimal(fare.total) != order.actual_fare:
        raise BusinessError(409, "PAYMENT_MISMATCH", "冻结账单金额不一致，请核查")


def reserved_promotion(db: Session, order: RideOrder):
    """D07 creates/releases holds; D05 only consumes an already locked reservation."""
    if order.promotion_version_id is None:
        if Decimal(order.fare_detail_json["discount"]) != 0:
            raise BusinessError(409, "PROMOTION_STATE_CONFLICT", "账单优惠缺少锁定版本")
        return None
    version = db.get(PromotionVersion, order.promotion_version_id)
    if version is None:
        raise BusinessError(409, "PROMOTION_STATE_CONFLICT", "优惠版本不存在")
    promotion = lock(db, Promotion, version.promotion_id)
    quota = lock(db, PromotionQuota, (version.promotion_id, order.passenger_id))
    hold = db.scalar(
        select(PromotionHold)
        .filter_by(order_id=order.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    discount = Decimal(order.fare_detail_json["discount"])
    if (
        hold is None
        or hold.account_id != order.passenger_id
        or hold.promotion_version_id != order.promotion_version_id
    ):
        raise BusinessError(409, "PROMOTION_STATE_CONFLICT", "优惠占用与订单不一致")
    if hold.status == "RELEASED" and discount == 0:
        return None
    if order.status == OrderStatus.COMPLETED and hold.status == "CONSUMED":
        return None
    if (
        hold.status != "RESERVED"
        or promotion is None
        or quota is None
        or promotion.reserved_count < 1
        or quota.reserved_count < 1
    ):
        raise BusinessError(409, "PROMOTION_STATE_CONFLICT", "缺少可核销的优惠预留")
    return promotion, quota, hold


def payment_event(db: Session, row: PaymentRecord) -> None:
    db.add(
        OutboxEvent(
            event_key=f"payment:{row.id}:{row.status}",
            aggregate_id=row.order_id,
            event_type="payment_changed",
            payload_json={
                "payment_id": str(row.id),
                "order_id": str(row.order_id),
                "status": row.status,
                "version": db.get(RideOrder, row.order_id).version,
                "updated_at": aware(row.updated_at).isoformat(),
            },
        )
    )


def claim(
    db: Session, principal: Principal, order_id: str, body: CreatePaymentRequest, key: str
) -> tuple[int, RequestDedup]:
    scope = {
        "account_scope": str(principal.account.id),
        "action": "payment.initiate",
        "request_key": key,
    }
    digest = payload_digest({"order_id": order_id, "body": body.model_dump(mode="json")})
    try:
        record = RequestDedup(
            **scope, payload_digest=digest, status="PROCESSING", expires_at=utcnow() + timedelta(days=7)
        )
        db.add(record)
        db.flush()
    except IntegrityError:
        db.rollback()
        record = db.scalar(
            select(RequestDedup)
            .filter_by(**scope)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        IdentityService.require_active(db, principal)
        if record is None:
            raise
        if record.payload_digest != digest:
            raise BusinessError(409, "IDEMPOTENCY_CONFLICT", "同一请求键不能用于不同支付内容")
        if not record.result_json or "payment_id" not in record.result_json:
            raise BusinessError(409, "REQUEST_IN_PROGRESS", "支付请求处理中，请保留原键查询")
        payment_id = int(record.result_json["payment_id"])
        db.commit()
        return payment_id, record
    order = locked_order(db, pk(db, order_id), principal)
    owned(db, principal.account, order)
    bill(order)
    if settings.app_env == "production" and order.actual_fare != 0:
        raise BusinessError(503, "PROVIDER_UNAVAILABLE", "生产环境未配置支付渠道")
    reserved_promotion(db, order)
    row = db.scalar(
        select(PaymentRecord)
        .where(PaymentRecord.order_id == order.id, PaymentRecord.status.in_(ACTIVE))
        .with_for_update()
    )
    if row is None:
        if order.status == OrderStatus.COMPLETED:
            raise BusinessError(409, "PAYMENT_STATE_CONFLICT", "已完成订单缺少成功支付记录，请核查")
        row = PaymentRecord(
            order_id=order.id,
            request_key="pay." + uuid4().hex,
            provider="INTERNAL" if order.actual_fare == 0 else body.channel,
            amount=order.actual_fare,
            status=PaymentStatus.CREATED,
            updated_at=utcnow(),
        )
        db.add(row)
        db.flush()
    record.result_json = {"payment_id": str(row.id)}
    db.commit()  # Durable before any channel call. PROCESSING is recoverable by this ID.
    return row.id, record


def confirm(
    db: Session, payment_id: int, result: TrustedPaymentResult, parameters: dict[str, str] | None = None
) -> PaymentDTO:
    """Only callers of PaymentPort/query/verification or internal zero logic invoke this."""
    try:
        candidate = db.get(PaymentRecord, payment_id)
        if candidate is None:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "支付记录不存在")
        order = locked_order(db, candidate.order_id)
        bill(order)
        promotion = reserved_promotion(db, order)
        row = lock(db, PaymentRecord, payment_id)
        if (
            result.request_key != row.request_key
            or result.provider != row.provider
            or result.order_no != order.order_no
            or Decimal(result.amount) != row.amount
            or row.amount != order.actual_fare
            or (row.provider_trade_no is not None and row.provider_trade_no != result.provider_trade_no)
            or (result.status == PaymentStatus.SUCCEEDED and not result.provider_trade_no)
        ):
            raise BusinessError(409, "PAYMENT_MISMATCH", "渠道结果与订单、金额或交易号不一致")
        if row.provider == "INTERNAL" and (
            row.amount != 0 or result.provider_trade_no != f"ZERO-{row.id}"
        ):
            raise BusinessError(409, "PAYMENT_MISMATCH", "内部确认仅适用于零元账单")
        if row.status == PaymentStatus.SUCCEEDED:
            response = dto(row)  # Old failure/pending notifications never downgrade success.
            db.commit()
            return response
        if row.status == PaymentStatus.FAILED and result.status != PaymentStatus.FAILED:
            raise BusinessError(409, "PAYMENT_STATE_CONFLICT", "已终结的失败支付需要渠道核查")
        if result.status == PaymentStatus.CREATED:
            raise BusinessError(409, "PAYMENT_STATE_CONFLICT", "渠道未提供可核实状态")
        previous = row.status
        if result.status == PaymentStatus.SUCCEEDED:
            if order.status != OrderStatus.WAIT_PAYMENT:
                raise BusinessError(409, "STATE_CONFLICT", "订单不能重复结算")
            order.status = transition(order.status, OrderEvent.PAYMENT_CONFIRMED)
            order.version += 1
            order.paid_at = utcnow()
            row.confirmed_at = naive(result.occurred_at)
            if promotion:
                activity, quota, hold = promotion
                activity.reserved_count -= 1
                activity.used_count += 1
                quota.reserved_count -= 1
                quota.used_count += 1
                hold.status, hold.changed_at = "CONSUMED", utcnow()
            db.add(
                SettlementEntry(
                    order_id=order.id,
                    driver_id=order.driver_id,
                    entry_type="INCOME",
                    reference_id=row.id,
                    amount=row.amount,
                    occurred_at=utcnow(),
                )
            )
            emit(
                db,
                order,
                order.passenger_id,
                "PAYMENT_CONFIRMED",
                OrderStatus.WAIT_PAYMENT,
                "服务端核实支付成功" if row.provider != "INTERNAL" else "零元账单内部确认",
            )
        # Pending/unknown can arrive out of order. UNKNOWN is conservatively retained.
        if row.status == PaymentStatus.UNKNOWN and result.status == PaymentStatus.PROCESSING:
            target = PaymentStatus.UNKNOWN
        else:
            target = result.status
        row.status = target
        row.provider_trade_no = result.provider_trade_no
        row.payment_parameters_json = (
            parameters if parameters is not None else row.payment_parameters_json
        )
        row.updated_at = utcnow()
        row.last_error = None
        if previous != row.status:
            # One event per persisted state; revisiting UNKNOWN does not duplicate it.
            key = f"payment:{row.id}:{row.status}"
            if db.scalar(select(OutboxEvent.id).filter_by(event_key=key).with_for_update()) is None:
                payment_event(db, row)
        db.flush()
        response = dto(row)
        db.commit()
        return response
    except Exception:
        db.rollback()
        raise


def unresolved(db: Session, payment_id: int, code: str) -> PaymentDTO:
    try:
        candidate = db.get(PaymentRecord, payment_id)
        locked_order(db, candidate.order_id)
        row = lock(db, PaymentRecord, payment_id)
        if row.status not in (PaymentStatus.SUCCEEDED, PaymentStatus.FAILED):
            row.status = PaymentStatus.UNKNOWN
            row.last_error = code
            row.updated_at = utcnow()
            if (
                db.scalar(select(OutboxEvent.id).filter_by(event_key=f"payment:{row.id}:UNKNOWN"))
                is None
            ):
                payment_event(db, row)
        response = dto(row)
        db.commit()
        return response
    except Exception:
        db.rollback()
        raise


def reconcile(db: Session, payment_id: int, port: PaymentPort | None) -> PaymentDTO:
    """Network is outside transactions. CREATED/missing restarts the original channel key."""
    row = db.get(PaymentRecord, payment_id)
    if row is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "支付记录不存在")
    if row.status in (PaymentStatus.SUCCEEDED, PaymentStatus.FAILED):
        response = dto(row)
        db.commit()
        return response
    order = db.get(RideOrder, row.order_id)
    snapshot = (
        row.id,
        row.request_key,
        row.provider_trade_no,
        row.provider,
        format(row.amount, ".2f"),
        order.order_no,
    )
    db.commit()
    if snapshot[3] == "INTERNAL":
        return confirm(
            db,
            payment_id,
            TrustedPaymentResult(
                provider="INTERNAL",
                provider_trade_no=f"ZERO-{payment_id}",
                request_key=snapshot[1],
                order_no=snapshot[5],
                amount=snapshot[4],
                status=PaymentStatus.SUCCEEDED,
                occurred_at=aware(utcnow()),
            ),
        )
    if port is None:
        return unresolved(db, payment_id, "PROVIDER_UNAVAILABLE")
    try:
        try:
            result = port.query(snapshot[1], snapshot[2])
            parameters = None
        except BusinessError as exc:
            if exc.status != 404 or snapshot[2] is not None:
                raise
            # Includes a crash before submission and an unknown outcome with no trade ID.
            # PaymentPort initiate is idempotent for this same durable provider key.
            initiated = port.initiate(snapshot[5], snapshot[4], snapshot[1], snapshot[3])
            result, parameters = initiated.result, initiated.payment_parameters
    except (TimeoutError, OSError):
        return unresolved(db, payment_id, "PROVIDER_TIMEOUT")
    except BusinessError as exc:
        if exc.status in (404, 503):
            return unresolved(db, payment_id, exc.code)
        raise
    return confirm(db, payment_id, result, parameters)


def initiate(
    db: Session,
    principal: Principal,
    order_id: str,
    body: CreatePaymentRequest,
    key: str,
    port: PaymentPort | None,
) -> PaymentDTO:
    if principal.account.role != Role.PASSENGER:
        raise BusinessError(403, "FORBIDDEN", "仅乘客本人可发起支付")
    if body.channel != "TEST":
        raise BusinessError(422, "UNSUPPORTED_CHANNEL", "当前仅接通 TEST 支付渠道")
    try:
        payment_id, record = claim(db, principal, order_id, body, key)
        if record.status == "COMPLETED" and "data" in record.result_json:
            return PaymentDTO.model_validate(record.result_json["data"])
        response = reconcile(db, payment_id, port)
        # Keep lock order: dedup first, then no business writes/locks afterwards.
        record = db.scalar(
            select(RequestDedup)
            .where(RequestDedup.id == record.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if record.status != "COMPLETED":
            record.status = "COMPLETED"
            record.result_json = {
                "payment_id": str(payment_id),
                "status_code": 201,
                "data": response.model_dump(mode="json"),
            }
        else:
            response = PaymentDTO.model_validate(record.result_json["data"])
        db.commit()
        return response
    except OperationalError as exc:
        db.rollback()
        if exc.orig.args and exc.orig.args[0] in (1205, 1213):
            raise BusinessError(409, "REQUEST_IN_PROGRESS", "支付处理中，请保留原请求键查询") from exc
        raise
    except Exception:
        db.rollback()
        raise


def get(db: Session, principal: Principal, payment_id: str, port: PaymentPort | None) -> PaymentDTO:
    row = db.get(PaymentRecord, pk(db, payment_id))
    if row is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "支付记录不存在")
    IdentityService.require_active(db, principal)
    owned(db, principal.account, db.get(RideOrder, row.order_id))
    return reconcile(db, row.id, port)


def notification(db: Session, provider: str, result: TrustedPaymentResult) -> PaymentDTO:
    if provider != "TEST" or result.provider != provider:
        raise BusinessError(422, "UNSUPPORTED_CHANNEL", "不支持的通知渠道")
    row = db.scalar(select(PaymentRecord).filter_by(request_key=result.request_key))
    if row is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "支付记录不存在")
    return confirm(db, row.id, result)


def reconcile_pending(db: Session, port: PaymentPort | None, limit: int = 100) -> list[dict[str, str]]:
    """Bounded one-shot scan for the worker; an individual review conflict does not block others."""
    if not 1 <= limit <= 1000:
        raise ValueError("limit must be between 1 and 1000")
    ids = list(
        db.scalars(
            select(PaymentRecord.id)
            .where(
                PaymentRecord.status.in_(
                    (
                        PaymentStatus.CREATED,
                        PaymentStatus.PROCESSING,
                        PaymentStatus.UNKNOWN,
                    )
                )
            )
            .order_by(PaymentRecord.updated_at, PaymentRecord.id)
            .limit(limit)
        )
    )
    db.commit()
    outcomes = []
    for payment_id in ids:
        try:
            result = reconcile(db, payment_id, port)
            outcomes.append({"payment_id": str(payment_id), "status": result.status})
        except BusinessError as exc:
            db.rollback()
            outcomes.append({"payment_id": str(payment_id), "review_code": exc.code})
    return outcomes
