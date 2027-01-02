"""C07 service tickets: complaint / no-show / appeal / termination requests.

Original content and evidence are append-only. Admins claim an OPEN ticket by
appending a record (status -> PROCESSING, handler_id = admin), then resolve it with
an expected_status conditional update plus an audit event. Approved TERMINATE tickets
delegate to D08 before taking ticket locks; order, bill, ticket and audit share a commit.
"""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.http import BusinessError, Page
from app.modules.admin.models import AuditEvent, ServiceTicket, TicketEvent
from app.modules.admin.schemas import (
    AppendTicketEventRequest,
    CreateTicketRequest,
    ResolveTicketRequest,
    TicketDecision,
    TicketDTO,
    TicketEventDTO,
    TicketEventType,
    TicketStatus,
    TicketType,
)
from app.modules.auth import files as auth_files
from app.modules.auth.schemas import Role
from app.modules.driver.models import DriverProfile
from app.modules.order.models import RideOrder
from app.modules.order.ports import Actor

RESOLVED = TicketStatus.RESOLVED.value
PROCESSING = TicketStatus.PROCESSING.value
OPEN = TicketStatus.OPEN.value


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _to_pk(value: str) -> int | None:
    text = str(value)
    return int(text) if text.isdigit() and int(text) > 0 else None


def _event_dto(row: TicketEvent) -> TicketEventDTO:
    return TicketEventDTO(
        id=str(row.id),
        ticket_id=str(row.ticket_id),
        actor_id=str(row.actor_id),
        event_type=row.event_type,
        content=row.content,
        file_id=str(row.file_id) if row.file_id is not None else None,
        created_at=_aware(row.created_at),
    )


def _ticket_dto(db: Session, ticket: ServiceTicket) -> TicketDTO:
    events = db.scalars(
        select(TicketEvent).filter_by(ticket_id=ticket.id).order_by(TicketEvent.id)
    ).all()
    return TicketDTO(
        id=str(ticket.id),
        order_id=str(ticket.order_id),
        ticket_type=ticket.ticket_type,
        status=ticket.status,
        content=ticket.content,
        evidence_file_ids=[str(event.file_id) for event in events if event.file_id is not None],
        result=ticket.result,
        handler_id=str(ticket.handler_id) if ticket.handler_id is not None else None,
        created_at=_aware(ticket.created_at),
        events=[_event_dto(event) for event in events],
    )


def _driver_profile_id(db: Session, account_id: int) -> int | None:
    return db.scalar(select(DriverProfile.id).filter_by(account_id=account_id))


def _related(db: Session, actor: Actor, order: RideOrder) -> bool:
    account_id = int(actor.account_id)
    if order.passenger_id == account_id:
        return True
    if actor.role == Role.DRIVER:
        return order.driver_id is not None and order.driver_id == _driver_profile_id(db, account_id)
    return False


def _visible(db: Session, actor: Actor, ticket: ServiceTicket) -> bool:
    if actor.role == Role.ADMIN or ticket.creator_id == int(actor.account_id):
        return True
    order = db.get(RideOrder, ticket.order_id)
    return order is not None and _related(db, actor, order)


def _owned_evidence(db: Session, account_id: int, file_id: str) -> int:
    row = auth_files.lookup(db, file_id)
    if row.owner_id != account_id or not row.storage_key.startswith("EVIDENCE/"):
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "资源不存在")
    return row.id


def create(db: Session, actor: Actor, request: CreateTicketRequest) -> TicketDTO:
    account_id = int(actor.account_id)
    pk = _to_pk(request.order_id)
    order = db.get(RideOrder, pk) if pk is not None else None
    if (
        order is None
        or actor.role not in (Role.PASSENGER, Role.DRIVER)
        or not _related(db, actor, order)
    ):
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "订单不存在")
    if request.ticket_type == TicketType.LOST_ITEM and (
        actor.role != Role.PASSENGER or order.status != "COMPLETED" or order.driver_id is None
    ):
        raise BusinessError(422, "INVALID_ARGUMENT", "请从本人已完成的行程发起遗失物品找回")
    if request.ticket_type == TicketType.TERMINATE and order.status != "IN_TRIP":
        raise BusinessError(422, "INVALID_ARGUMENT", "行程开始后才可提交异常终止工单")
    if request.ticket_type == TicketType.REFUND:
        db.refresh(order, with_for_update=True)
        if actor.role != Role.PASSENGER or order.status != "COMPLETED" or order.paid_at is None:
            raise BusinessError(422, "INVALID_ARGUMENT", "仅可为本人已支付完成的订单申请退款")
        existing = db.scalar(
            select(ServiceTicket.id).where(
                ServiceTicket.order_id == order.id,
                ServiceTicket.ticket_type == "REFUND",
                ServiceTicket.status.in_((OPEN, PROCESSING)),
            )
        )
        if existing:
            raise BusinessError(409, "STATE_CONFLICT", "该订单已有待处理退款申请，请查看处理进度")
    file_ids = [_owned_evidence(db, account_id, file_id) for file_id in request.evidence_file_ids]
    ticket = ServiceTicket(
        order_id=order.id,
        creator_id=account_id,
        ticket_type=request.ticket_type.value,
        status=OPEN,
        content=request.content,
    )
    db.add(ticket)
    db.flush()
    db.add(
        TicketEvent(
            ticket_id=ticket.id,
            actor_id=account_id,
            event_type=TicketEventType.CREATED.value,
            content=request.content,
            file_id=file_ids[0] if file_ids else None,
        )
    )
    for file_id in file_ids[1:]:
        db.add(
            TicketEvent(
                ticket_id=ticket.id,
                actor_id=account_id,
                event_type=TicketEventType.EVIDENCE.value,
                content="提交证据材料",
                file_id=file_id,
            )
        )
    db.commit()
    db.refresh(ticket)
    return _ticket_dto(db, ticket)


def append(
    db: Session, actor: Actor, ticket_id: str, request: AppendTicketEventRequest
) -> TicketEventDTO:
    pk = _to_pk(ticket_id)
    ticket = db.get(ServiceTicket, pk, populate_existing=True, with_for_update=True) if pk else None
    if ticket is None or not _visible(db, actor, ticket):
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "工单不存在")
    account_id = int(actor.account_id)
    file_id = _owned_evidence(db, account_id, request.file_id) if request.file_id is not None else None
    conflict = {"ticket_id": str(ticket.id), "status": ticket.status}
    if ticket.status == RESOLVED:
        raise BusinessError(409, "STATE_CONFLICT", "已结单的工单不能追加记录", conflict)
    if actor.role == Role.ADMIN:
        # 管理员的首次追加即受理：记录经办人，之后才可按受控证据权限读取材料。
        if ticket.status == PROCESSING and ticket.handler_id not in (None, account_id):
            raise BusinessError(409, "STATE_CONFLICT", "其他管理员正在处理该工单", conflict)
        if ticket.status == OPEN:
            ticket.status = PROCESSING
            ticket.handler_id = account_id
    event = TicketEvent(
        ticket_id=ticket.id,
        actor_id=account_id,
        event_type=request.event_type.value,
        content=request.content,
        file_id=file_id,
    )
    db.add(event)
    db.commit()
    db.refresh(event)
    return _event_dto(event)


def resolve(
    db: Session,
    actor: Actor,
    ticket_id: str,
    request: ResolveTicketRequest,
    key: str,
    *,
    trace_id: str = "",
) -> TicketDTO:
    """管理员处置：expected_status 条件更新 + 审计。Idempotency-Key 接入沿用 C03 遗留。"""
    pk = _to_pk(ticket_id)
    candidate = db.get(ServiceTicket, pk) if pk else None
    if (
        candidate is not None
        and candidate.ticket_type == "TERMINATE"
        and request.decision == TicketDecision.RESOLVED
    ):
        from app.modules.order.termination import resolve as terminate

        return terminate(db, actor, pk, request, key or uuid4().hex, trace_id=trace_id)
    ticket = db.get(ServiceTicket, pk, populate_existing=True, with_for_update=True) if pk else None
    if ticket is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "工单不存在")
    conflict = {"ticket_id": str(ticket.id), "status": ticket.status}
    if ticket.status == RESOLVED:
        raise BusinessError(409, "STATE_CONFLICT", "工单已结单", conflict)
    if ticket.status != request.expected_status.value:
        raise BusinessError(409, "STATE_CONFLICT", "工单状态已变化，请刷新", conflict)
    admin_id = int(actor.account_id)
    if ticket.status == PROCESSING and ticket.handler_id not in (None, admin_id):
        raise BusinessError(409, "STATE_CONFLICT", "其他管理员正在处理该工单", conflict)
    accepted = request.decision == TicketDecision.RESOLVED
    before = {
        "status": ticket.status,
        "handler_id": str(ticket.handler_id) if ticket.handler_id is not None else None,
    }
    result = db.execute(
        update(ServiceTicket)
        .where(ServiceTicket.id == ticket.id, ServiceTicket.status == request.expected_status.value)
        .values(
            status=RESOLVED,
            result=request.reason,
            handler_id=admin_id,
            valid_complaint=accepted and ticket.ticket_type != "LOST_ITEM",
        )
        .execution_options(synchronize_session=False)
    )
    if result.rowcount != 1:
        raise BusinessError(409, "STATE_CONFLICT", "工单状态已变化，请刷新", conflict)
    db.refresh(ticket)
    db.add(
        TicketEvent(
            ticket_id=ticket.id,
            actor_id=admin_id,
            event_type=TicketEventType.RESOLVED.value,
            content=request.reason,
            file_id=None,
        )
    )
    db.add(
        AuditEvent(
            actor_id=admin_id,
            object_type="SERVICE_TICKET",
            object_id=str(ticket.id),
            action="RESOLVE" if accepted else "REJECT",
            change_json={
                "before": before,
                "after": {
                    "status": ticket.status,
                    "result": ticket.result,
                    "decision": request.decision.value,
                    "valid_complaint": ticket.valid_complaint,
                },
            },
            reason=request.reason,
            trace_id=trace_id or uuid4().hex,
        )
    )
    db.commit()
    return _ticket_dto(db, ticket)


def list_tickets(
    db: Session,
    actor: Actor,
    *,
    order_id: str | None = None,
    ticket_type: TicketType | None = None,
    status: TicketStatus | None = None,
    own_only: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> Page[TicketDTO]:
    stmt = select(ServiceTicket)
    if actor.role == Role.DRIVER:
        assigned = select(RideOrder.id).where(
            RideOrder.driver_id.in_(select(DriverProfile.id).filter_by(account_id=int(actor.account_id)))
        )
        stmt = stmt.where(
            (ServiceTicket.creator_id == int(actor.account_id))
            | ((ServiceTicket.ticket_type == "LOST_ITEM") & ServiceTicket.order_id.in_(assigned))
        )
    elif own_only or actor.role != Role.ADMIN:
        stmt = stmt.where(ServiceTicket.creator_id == int(actor.account_id))
    if order_id is not None:
        pk = _to_pk(order_id)
        if pk is None:
            return Page[TicketDTO](items=[], page=page, page_size=page_size, total=0)
        stmt = stmt.where(ServiceTicket.order_id == pk)
    if ticket_type is not None:
        stmt = stmt.where(ServiceTicket.ticket_type == ticket_type.value)
    if status is not None:
        stmt = stmt.where(ServiceTicket.status == status.value)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(ServiceTicket.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page[TicketDTO](
        items=[_ticket_dto(db, row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


def get_ticket(db: Session, actor: Actor, ticket_id: str) -> TicketDTO:
    pk = _to_pk(ticket_id)
    ticket = db.get(ServiceTicket, pk) if pk is not None else None
    if ticket is None or not _visible(db, actor, ticket):
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "工单不存在")
    return _ticket_dto(db, ticket)
