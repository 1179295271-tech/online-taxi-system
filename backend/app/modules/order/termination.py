"""C07 approved termination: ticket, actual bill, occupancy and audit commit together."""

from uuid import uuid4

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.admin.models import AuditEvent, ServiceTicket, TicketEvent
from app.modules.admin.schemas import ResolveTicketRequest, TicketDTO
from app.modules.auth.models import UserAccount
from app.modules.auth.service import utcnow
from app.modules.driver.models import DriverProfile
from app.modules.intelligent.models import RouteQuote

from . import requests
from .payment import locked_order
from .policies import OrderEvent, transition
from .ports import Actor
from .service import emit, lock
from .trip import freeze_bill


def resolve(
    db: Session,
    actor: Actor,
    ticket_id: int,
    body: ResolveTicketRequest,
    key: str,
    *,
    trace_id: str = "",
) -> TicketDTO:
    from app.modules.admin.tickets import _ticket_dto

    if actor.role != "ADMIN":
        raise BusinessError(403, "FORBIDDEN", "仅管理员可批准异常终止")
    try:
        record, replay = requests.claim(
            db,
            int(actor.account_id),
            "ticket.terminate",
            str(ticket_id),
            body.model_dump(mode="json"),
            key,
        )
        candidate = db.get(ServiceTicket, ticket_id)
        if candidate is None:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "工单不存在")
        order = locked_order(db, candidate.order_id, actor_id=int(actor.account_id))
        admin = db.get(UserAccount, int(actor.account_id))
        if admin is None or admin.role != "ADMIN" or admin.status != "ACTIVE":
            raise BusinessError(403, "FORBIDDEN", "管理员账户不可用")
        ticket = lock(db, ServiceTicket, ticket_id)
        if replay:
            response = TicketDTO.model_validate(record.result_json["data"])
            db.commit()
            return response
        if (
            ticket.order_id != order.id
            or ticket.ticket_type != "TERMINATE"
            or body.decision != "RESOLVED"
            or ticket.status != body.expected_status
            or ticket.status == "RESOLVED"
            or (ticket.status == "PROCESSING" and ticket.handler_id not in (None, admin.id))
        ):
            raise BusinessError(409, "STATE_CONFLICT", "工单已变化或由其他管理员处理")
        driver = db.get(DriverProfile, order.driver_id) if order.driver_id else None
        if order.status != "IN_TRIP" or driver is None or driver.busy_order_id != order.id:
            raise BusinessError(409, "STATE_CONFLICT", "当前行程不能异常终止，请刷新工单与订单")
        now = utcnow()
        if order.started_at is None or now < order.started_at:
            raise BusinessError(409, "STATE_CONFLICT", "终止时刻早于载客开始时刻")
        before = order.status
        previous_review = order.billing_review_reason
        previous_billing_status = order.billing_status
        valid = freeze_bill(db, order, db.get(RouteQuote, order.quote_id), driver, now)
        if not valid:
            # Persist the review evidence, without closing the ticket or inventing a bill.
            if (
                previous_billing_status != "REVIEW_REQUIRED"
                or order.billing_review_reason != previous_review
            ):
                order.version += 1
                emit(
                    db,
                    order,
                    admin.id,
                    "BILLING_REVIEW",
                    before,
                    f"异常终止转核查：{order.billing_review_reason}",
                )
            db.add(
                AuditEvent(
                    actor_id=admin.id,
                    object_type="SERVICE_TICKET",
                    object_id=str(ticket.id),
                    action="TERMINATION_REVIEW",
                    change_json={
                        "order_id": str(order.id),
                        "review_reason": order.billing_review_reason,
                    },
                    reason=body.reason,
                    trace_id=trace_id or uuid4().hex,
                )
            )
            # The same command can be retried once valid observations become available.
            db.delete(record)
            db.commit()
            raise BusinessError(
                409,
                "BILLING_REVIEW_REQUIRED",
                "实际观测不足或异常，工单保留待处理",
                {"order_id": str(order.id), "reason": order.billing_review_reason},
            )
        order.status = transition(before, OrderEvent.APPROVED_TERMINATION)
        order.version += 1
        emit(db, order, admin.id, "APPROVED_TERMINATION", before, body.reason)
        ticket.status, ticket.handler_id = "RESOLVED", admin.id
        ticket.valid_complaint, ticket.result = True, body.reason
        db.add(
            TicketEvent(
                ticket_id=ticket.id, actor_id=admin.id, event_type="RESOLVED", content=body.reason
            )
        )
        db.add(
            AuditEvent(
                actor_id=admin.id,
                object_type="SERVICE_TICKET",
                object_id=str(ticket.id),
                action="TERMINATE",
                change_json={
                    "order_id": str(order.id),
                    "before": before,
                    "after": order.status,
                    "actual_fare": format(order.actual_fare, ".2f"),
                },
                reason=body.reason,
                trace_id=trace_id or uuid4().hex,
            )
        )
        db.flush()
        response = _ticket_dto(db, ticket)
        record.status, record.result_json = "COMPLETED", {"data": response.model_dump(mode="json")}
        db.commit()
        return response
    except OperationalError as exc:
        db.rollback()
        if exc.orig.args and exc.orig.args[0] in (1205, 1213):
            raise BusinessError(
                409, "REQUEST_IN_PROGRESS", "终止命令并发处理中，请使用原请求键重试"
            ) from exc
        raise
    except Exception:
        db.rollback()
        raise
