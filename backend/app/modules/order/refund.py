"""D08 durable approved refund -> channel without locks -> unique income reversal."""

from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.admin.models import AuditEvent, ServiceTicket
from app.modules.auth.service import IdentityService, Principal, utcnow

from . import requests
from .models import OutboxEvent, PaymentRecord, RefundRecord, RequestDedup, RideOrder, SettlementEntry
from .payment import bill, locked_order
from .ports import PaymentPort, TrustedRefundResult
from .read import aware, naive, pk
from .schemas import RefundDTO, RefundRequest
from .service import lock


def dto(db: Session, row: RefundRecord) -> RefundDTO:
    payment = db.get(PaymentRecord, row.payment_id)
    return RefundDTO(
        id=str(row.id),
        payment_id=str(row.payment_id),
        order_id=str(payment.order_id),
        ticket_id=str(row.ticket_id) if row.ticket_id else None,
        amount=format(row.amount, ".2f"),
        status=row.status,
        provider_ref=row.provider_ref,
        confirmed_at=aware(row.confirmed_at),
        created_at=aware(row.created_at),
        updated_at=aware(row.updated_at or row.created_at),
        last_error=row.last_error,
    )


def event(db: Session, row: RefundRecord, order: RideOrder) -> None:
    key = f"refund:{row.id}:{row.status}"
    if db.scalar(select(OutboxEvent.id).filter_by(event_key=key).with_for_update()) is None:
        db.add(
            OutboxEvent(
                event_key=key,
                aggregate_id=order.id,
                event_type="refund_changed",
                payload_json={
                    "order_id": str(order.id),
                    "refund_id": str(row.id),
                    "status": row.status,
                    "version": order.version,
                    "updated_at": aware(row.updated_at).isoformat(),
                },
            )
        )


def claim(db: Session, principal: Principal, body: RefundRequest, key: str, trace_id: str):
    record, replay = requests.claim(
        db, principal.account.id, "refund.initiate", body.payment_id, body.model_dump(mode="json"), key
    )
    if replay:
        IdentityService.require_active(db, principal)
        refund_id = int(record.result_json["refund_id"])
        db.commit()
        return refund_id, record
    candidate = db.get(PaymentRecord, pk(db, body.payment_id))
    if candidate is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "支付记录不存在")
    order = locked_order(db, candidate.order_id, principal)
    ticket = lock(db, ServiceTicket, pk(db, body.ticket_id))
    if (
        ticket is None
        or ticket.order_id != order.id
        or ticket.status != "RESOLVED"
        or ticket.valid_complaint is not True
        or ticket.handler_id is None
    ):
        raise BusinessError(409, "REFUND_NOT_APPROVED", "须提供本订单已批准的有效工单")
    payment = lock(db, PaymentRecord, candidate.id)
    bill(order)
    if (
        order.status != "COMPLETED"
        or payment.status != "SUCCEEDED"
        or not payment.provider_trade_no
        or payment.amount != order.actual_fare
    ):
        raise BusinessError(409, "REFUND_NOT_ALLOWED", "仅成功结算的原支付可退款")
    if Decimal(body.amount) <= 0:
        raise BusinessError(422, "INVALID_ARGUMENT", "退款金额须大于零")
    if settings.app_env == "production" and payment.provider == "TEST":
        raise BusinessError(503, "PROVIDER_UNAVAILABLE", "生产环境未配置退款渠道")
    row = db.scalar(
        select(RefundRecord)
        .filter_by(ticket_id=ticket.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if row is not None:
        if (
            row.payment_id != payment.id
            or row.amount != Decimal(body.amount)
            or row.reason != body.reason
        ):
            raise BusinessError(409, "IDEMPOTENCY_CONFLICT", "本工单已有不同的退款请求")
    else:
        reserved = sum(
            db.scalars(
                select(RefundRecord.amount)
                .where(RefundRecord.payment_id == payment.id, RefundRecord.status != "FAILED")
                .order_by(RefundRecord.id)
                .with_for_update()
            ),
            Decimal(0),
        )
        income = db.scalar(
            select(SettlementEntry).filter_by(entry_type="INCOME", reference_id=payment.id)
        )
        if (
            income is None
            or income.order_id != order.id
            or income.driver_id != order.driver_id
            or income.amount != payment.amount
        ):
            raise BusinessError(409, "REFUND_STATE_CONFLICT", "缺少一致的原收入流水")
        if Decimal(reserved) + Decimal(body.amount) > payment.amount:
            raise BusinessError(409, "REFUND_LIMIT_EXCEEDED", "超过原支付可退余额，未决退款仍占用余额")
        row = RefundRecord(
            payment_id=payment.id,
            ticket_id=ticket.id,
            actor_id=principal.account.id,
            reason=body.reason,
            request_key="ref." + uuid4().hex,
            amount=Decimal(body.amount),
            status="PENDING",
            updated_at=utcnow(),
        )
        db.add(row)
        db.flush()
        event(db, row, order)
        db.add(
            AuditEvent(
                actor_id=principal.account.id,
                object_type="REFUND",
                object_id=str(row.id),
                action="REQUEST",
                change_json={
                    "ticket_id": str(ticket.id),
                    "payment_id": str(payment.id),
                    "amount": body.amount,
                },
                reason=body.reason,
                trace_id=trace_id or uuid4().hex,
            )
        )
    record.result_json = {"refund_id": str(row.id)}
    db.commit()
    return row.id, record


def apply_result(
    db: Session, refund_id: int, result: TrustedRefundResult | None, error: str | None = None
) -> RefundDTO:
    try:
        candidate = db.get(RefundRecord, refund_id)
        if candidate is None:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "退款不存在")
        payment = db.get(PaymentRecord, candidate.payment_id)
        order = locked_order(db, payment.order_id)
        # Same lock order as claim: order -> ticket -> payment -> refund.
        if candidate.ticket_id is not None:
            lock(db, ServiceTicket, candidate.ticket_id)
        payment = lock(db, PaymentRecord, candidate.payment_id)
        row = lock(db, RefundRecord, refund_id)
        if result is not None and (
            result.provider != payment.provider
            or result.request_key != row.request_key
            or result.original_trade_no != payment.provider_trade_no
            or Decimal(result.amount) != row.amount
            or (row.provider_ref is not None and row.provider_ref != result.provider_ref)
            or (result.status == "CONFIRMED" and not result.provider_ref)
        ):
            raise BusinessError(409, "REFUND_MISMATCH", "退款渠道结果与原支付、金额或请求不一致")
        if row.status == "CONFIRMED":
            response = dto(db, row)
            db.commit()
            return response
        if row.status == "FAILED":
            if result is not None and result.status != "FAILED":
                raise BusinessError(409, "REFUND_STATE_CONFLICT", "已失败退款收到不同终态，须渠道核查")
            response = dto(db, row)
            db.commit()
            return response
        if payment.status != "SUCCEEDED" or order.status != "COMPLETED":
            raise BusinessError(409, "REFUND_STATE_CONFLICT", "原支付或订单状态不一致")
        before = row.status
        target = result.status if result else "UNKNOWN"
        if before == "UNKNOWN" and target == "PENDING":
            target = "UNKNOWN"
        if target == "CONFIRMED":
            total = sum(
                db.scalars(
                    select(RefundRecord.amount)
                    .where(
                        RefundRecord.payment_id == payment.id,
                        RefundRecord.status == "CONFIRMED",
                        RefundRecord.id != row.id,
                    )
                    .order_by(RefundRecord.id)
                    .with_for_update()
                ),
                Decimal(0),
            )
            if Decimal(total) + row.amount > payment.amount:
                raise BusinessError(409, "REFUND_LIMIT_EXCEEDED", "确认退款超过原支付金额")
            income = db.scalar(
                select(SettlementEntry).filter_by(entry_type="INCOME", reference_id=payment.id)
            )
            if income is None or income.amount != payment.amount or income.driver_id != order.driver_id:
                raise BusinessError(409, "REFUND_STATE_CONFLICT", "原收入流水不一致")
            db.add(
                SettlementEntry(
                    order_id=order.id,
                    driver_id=order.driver_id,
                    entry_type="REFUND",
                    reference_id=row.id,
                    amount=-row.amount,
                    occurred_at=utcnow(),
                )
            )
            row.confirmed_at = naive(result.occurred_at)
        row.status, row.updated_at, row.last_error = target, utcnow(), error
        if result:
            row.provider_ref = result.provider_ref
        event(db, row, order)
        if before != row.status:
            db.add(
                AuditEvent(
                    actor_id=None,
                    object_type="REFUND",
                    object_id=str(row.id),
                    action="CONFIRM" if target == "CONFIRMED" else "RECONCILE",
                    change_json={
                        "before": before,
                        "after": target,
                        "payment_id": str(payment.id),
                        "amount": format(row.amount, ".2f"),
                    },
                    reason="核实渠道退款结果" if result else "渠道未决，保留原键恢复",
                    trace_id=uuid4().hex,
                )
            )
        db.flush()
        response = dto(db, row)
        db.commit()
        return response
    except Exception:
        db.rollback()
        raise


def reconcile(db: Session, refund_id: int, port: PaymentPort | None) -> RefundDTO:
    row = db.get(RefundRecord, refund_id)
    if row is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "退款不存在")
    if row.status in ("CONFIRMED", "FAILED"):
        response = dto(db, row)
        db.commit()
        return response
    payment = db.get(PaymentRecord, row.payment_id)
    if row.ticket_id is None or row.actor_id is None or not row.reason:
        raise BusinessError(409, "REFUND_APPROVAL_MISSING", "历史未决退款缺少批准依据，须人工核查")
    if settings.app_env == "production" and payment.provider == "TEST":
        raise BusinessError(503, "PROVIDER_UNAVAILABLE", "生产环境未配置退款渠道")
    snapshot = row.request_key, payment.provider_trade_no, format(row.amount, ".2f")
    db.commit()  # Never hold business locks across provider calls.
    if port is None:
        return apply_result(db, refund_id, None, "PROVIDER_UNAVAILABLE")
    try:
        try:
            result = port.query_refund(snapshot[0])
        except BusinessError as exc:
            if exc.status != 404:
                raise
            result = port.refund(snapshot[1], snapshot[2], snapshot[0])
    except (TimeoutError, OSError):
        return apply_result(db, refund_id, None, "PROVIDER_TIMEOUT")
    except BusinessError as exc:
        if exc.status in (404, 503):
            return apply_result(db, refund_id, None, exc.code)
        raise
    return apply_result(db, refund_id, result)


def initiate(
    db: Session,
    principal: Principal,
    body: RefundRequest,
    key: str,
    port: PaymentPort | None,
    *,
    trace_id: str = "",
) -> RefundDTO:
    if principal.account.role != "ADMIN":
        raise BusinessError(403, "FORBIDDEN", "仅管理员可执行批准退款")
    try:
        refund_id, record = claim(db, principal, body, key, trace_id)
        if record.status == "COMPLETED":
            return RefundDTO.model_validate(record.result_json["data"])
        response = reconcile(db, refund_id, port)
        record = db.scalar(
            select(RequestDedup)
            .filter_by(id=record.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if record.status != "COMPLETED":
            record.status, record.result_json = (
                "COMPLETED",
                {"refund_id": str(refund_id), "data": response.model_dump(mode="json")},
            )
        else:
            response = RefundDTO.model_validate(record.result_json["data"])
        db.commit()
        return response
    except OperationalError as exc:
        db.rollback()
        if exc.orig.args and exc.orig.args[0] in (1205, 1213):
            raise BusinessError(409, "REQUEST_IN_PROGRESS", "退款并发处理中，请使用原键重试") from exc
        raise
    except Exception:
        db.rollback()
        raise


def reconcile_pending(db: Session, port: PaymentPort | None, limit: int = 100) -> list[dict]:
    if not 1 <= limit <= 1000:
        raise ValueError("limit must be between 1 and 1000")
    ids = list(
        db.scalars(
            select(RefundRecord.id)
            .where(RefundRecord.status.in_(("PENDING", "UNKNOWN")))
            .order_by(RefundRecord.updated_at, RefundRecord.id)
            .limit(limit)
        )
    )
    db.commit()
    outcomes = []
    for identity in ids:
        try:
            result = reconcile(db, identity, port)
            outcomes.append({"refund_id": str(identity), "status": result.status})
        except BusinessError as exc:
            db.rollback()
            outcomes.append({"refund_id": str(identity), "review_code": exc.code})
    return outcomes
