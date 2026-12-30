"""C09 admin order monitoring and operation reports (read-only facts).

监控只读订单、日志、支付、结算与工单事实，不改写业务数据。报表口径写在响应
`definitions` 中：订单按 created_at、成功收款按 confirmed_at、司机结算按
occurred_at 落入左闭右开区间 [from, to)；日序列按北京时间（UTC+8）归桶。
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.http import BusinessError, Page
from app.modules.admin.models import ServiceTicket, VehicleType
from app.modules.admin.schemas import (
    AdminOrderDTO,
    AdminOrderLogDTO,
    AdminReportDTO,
    ReportDailyPoint,
    ReportOrderSummary,
    ReportPaymentSummary,
    ReportSettlementSummary,
    ReportStatusCount,
)
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverProfile, Vehicle
from app.modules.intelligent.models import RouteQuote
from app.modules.order.models import OrderStatusLog, PaymentRecord, RideOrder, SettlementEntry
from app.modules.order.read import DISPLAY
from app.modules.order.schemas import BillingStatus, OrderStatus, OrderType, PaymentStatus

OPEN_TICKET_STATUSES = ("OPEN", "PROCESSING")
BJ_OFFSET = timedelta(hours=8)
MAX_REPORT_RANGE = timedelta(days=366)

REPORT_DEFINITIONS = {
    "timezone": "日序列按北京时间（UTC+8）归桶；所有区间均为左闭右开 [from, to)",
    "orders": "按订单创建时间 created_at 落入区间统计；abnormal_observation 为观测待核查（billing_status=REVIEW_REQUIRED）的订单数",
    "payments": "成功收款：payment_record.status=SUCCEEDED 且 confirmed_at 落入区间",
    "settlements": "司机结算流水：settlement_entry.occurred_at 落入区间；INCOME 入账为正、REFUND 退款冲正为负，net_income=INCOME 合计−REFUND 合计",
    "vehicle_type_id": "给定时，订单、成功收款与结算流水均只统计该车型关联的订单",
    "daily": "每日序列：orders_created 按订单创建时间、payments_succeeded/collected_total 按收款确认时间归入北京时间日期",
}


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def _money(value: Decimal) -> str:
    return f"{value:.2f}"


def _admin_order_dto(db: Session, order: RideOrder) -> AdminOrderDTO:
    passenger = db.get(UserAccount, order.passenger_id)
    driver_profile = db.get(DriverProfile, order.driver_id) if order.driver_id else None
    driver_account = (
        db.get(UserAccount, driver_profile.account_id) if driver_profile is not None else None
    )
    vehicle = db.get(Vehicle, order.vehicle_id) if order.vehicle_id else None
    quote = db.get(RouteQuote, order.quote_id)
    payment = db.scalar(
        select(PaymentRecord).filter_by(order_id=order.id).order_by(PaymentRecord.id.desc()).limit(1)
    )
    logs = db.scalars(
        select(OrderStatusLog).filter_by(order_id=order.id).order_by(OrderStatusLog.id)
    ).all()
    open_tickets = (
        db.scalar(
            select(func.count(ServiceTicket.id)).where(
                ServiceTicket.order_id == order.id,
                ServiceTicket.status.in_(OPEN_TICKET_STATUSES),
            )
        )
        or 0
    )
    status = OrderStatus(order.status)
    return AdminOrderDTO(
        id=str(order.id),
        order_no=order.order_no,
        order_type=order.order_type,
        status=status,
        display_status=DISPLAY[status],
        version=order.version,
        vehicle_type_id=str(order.vehicle_type_id),
        passenger_id=str(order.passenger_id),
        passenger_name=passenger.display_name if passenger is not None else "",
        driver_id=str(driver_profile.id) if driver_profile is not None else None,
        driver_name=driver_account.display_name if driver_account is not None else None,
        vehicle_plate=vehicle.plate_no if vehicle is not None else None,
        created_at=_aware(order.created_at),
        appointment_at=_aware(order.appointment_at),
        accepted_at=_aware(order.accepted_at),
        ended_at=_aware(order.ended_at),
        paid_at=_aware(order.paid_at),
        estimated_fare=quote.fare_json["total"] if quote is not None else "0.00",
        actual_fare=_money(order.actual_fare) if order.actual_fare is not None else None,
        billing_status=BillingStatus(order.billing_status),
        billing_review_reason=order.billing_review_reason,
        payment_status=PaymentStatus(payment.status) if payment is not None else None,
        payment_id=str(payment.id) if payment is not None else None,
        open_tickets=open_tickets,
        status_history=[
            AdminOrderLogDTO(
                from_status=OrderStatus(log.from_status) if log.from_status else None,
                to_status=OrderStatus(log.to_status),
                event=log.event_key.rsplit(":", 1)[-1],
                actor_id=str(log.actor_id) if log.actor_id is not None else None,
                reason=log.reason,
                occurred_at=_aware(log.occurred_at),
            )
            for log in logs
        ],
    )


def list_admin_orders(
    db: Session,
    *,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    status: OrderStatus | None = None,
    order_type: OrderType | None = None,
    order_no: str | None = None,
    order_id: str | None = None,
    abnormal: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> Page[AdminOrderDTO]:
    if from_at is not None and to_at is not None and from_at >= to_at:
        raise BusinessError(422, "INVALID_ARGUMENT", "时间区间须满足 from < to")
    stmt = select(RideOrder)
    if from_at is not None:
        stmt = stmt.where(RideOrder.created_at >= _naive(from_at))
    if to_at is not None:
        stmt = stmt.where(RideOrder.created_at < _naive(to_at))
    if status is not None:
        stmt = stmt.where(RideOrder.status == status.value)
    if order_type is not None:
        stmt = stmt.where(RideOrder.order_type == order_type.value)
    if order_no:
        stmt = stmt.where(RideOrder.order_no == order_no)
    if order_id is not None:
        numeric = str(order_id)
        if not (numeric.isascii() and numeric.isdigit() and int(numeric) > 0):
            return Page[AdminOrderDTO](items=[], page=page, page_size=page_size, total=0)
        stmt = stmt.where(RideOrder.id == int(numeric))
    if abnormal is not None:
        open_ticket = select(ServiceTicket.order_id).where(
            ServiceTicket.status.in_(OPEN_TICKET_STATUSES)
        )
        condition = or_(
            RideOrder.billing_status == BillingStatus.REVIEW_REQUIRED.value,
            RideOrder.id.in_(open_ticket),
        )
        stmt = stmt.where(condition if abnormal else ~condition)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    orders = db.scalars(
        stmt.order_by(RideOrder.created_at.desc(), RideOrder.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page[AdminOrderDTO](
        items=[_admin_order_dto(db, order) for order in orders],
        page=page,
        page_size=page_size,
        total=total,
    )


def admin_report(
    db: Session, *, from_at: datetime, to_at: datetime, vehicle_type_id: str | None = None
) -> AdminReportDTO:
    start, end = _naive(from_at), _naive(to_at)
    if start >= end:
        raise BusinessError(422, "INVALID_ARGUMENT", "时间区间须满足 from < to")
    if end - start > MAX_REPORT_RANGE:
        raise BusinessError(422, "INVALID_ARGUMENT", "时间区间不能超过 366 天")
    type_pk = None
    if vehicle_type_id is not None:
        text = str(vehicle_type_id)
        type_pk = int(text) if text.isdigit() and int(text) > 0 else None
        if type_pk is None or db.get(VehicleType, type_pk) is None:
            raise BusinessError(422, "INVALID_ARGUMENT", "车型不存在")
    order_filters = [RideOrder.created_at >= start, RideOrder.created_at < end]
    if type_pk is not None:
        order_filters.append(RideOrder.vehicle_type_id == type_pk)
    orders = db.scalars(select(RideOrder).where(*order_filters)).all()
    by_status = {status.value: 0 for status in OrderStatus}
    for order in orders:
        by_status[order.status] += 1
    orders_summary = ReportOrderSummary(
        total=len(orders),
        immediate=sum(1 for o in orders if o.order_type == OrderType.IMMEDIATE.value),
        reservation=sum(1 for o in orders if o.order_type == OrderType.RESERVATION.value),
        completed=by_status[OrderStatus.COMPLETED.value],
        cancelled=by_status[OrderStatus.CANCELLED.value],
        abnormal_observation=sum(
            1 for o in orders if o.billing_status == BillingStatus.REVIEW_REQUIRED.value
        ),
        by_status=[
            ReportStatusCount(status=OrderStatus(status), count=count)
            for status, count in by_status.items()
        ],
    )
    payment_filters = [
        PaymentRecord.status == PaymentStatus.SUCCEEDED.value,
        PaymentRecord.confirmed_at >= start,
        PaymentRecord.confirmed_at < end,
    ]
    settlement_filters = [SettlementEntry.occurred_at >= start, SettlementEntry.occurred_at < end]
    if type_pk is not None:
        type_orders = select(RideOrder.id).where(RideOrder.vehicle_type_id == type_pk)
        payment_filters.append(PaymentRecord.order_id.in_(type_orders))
        settlement_filters.append(SettlementEntry.order_id.in_(type_orders))
    paid_rows = db.execute(
        select(PaymentRecord.confirmed_at, PaymentRecord.amount).where(*payment_filters)
    ).all()
    collected = sum((amount for _, amount in paid_rows), Decimal(0))
    income_rows = db.scalars(
        select(SettlementEntry.amount).where(*settlement_filters, SettlementEntry.entry_type == "INCOME")
    ).all()
    refund_rows = db.scalars(
        select(SettlementEntry.amount).where(*settlement_filters, SettlementEntry.entry_type == "REFUND")
    ).all()
    income = sum(income_rows, Decimal(0))
    refund_signed = sum(refund_rows, Decimal(0))
    first_day = (start + BJ_OFFSET).date()
    last_day = (end - timedelta(microseconds=1) + BJ_OFFSET).date()
    days: list[str] = []
    day = first_day
    while day <= last_day:
        days.append(day.isoformat())
        day += timedelta(days=1)
    buckets: dict[str, list] = {d: [0, 0, Decimal(0)] for d in days}
    for order in orders:
        key = (order.created_at + BJ_OFFSET).date().isoformat()
        if key in buckets:
            buckets[key][0] += 1
    for confirmed_at, amount in paid_rows:
        key = (confirmed_at + BJ_OFFSET).date().isoformat()
        if key in buckets:
            buckets[key][1] += 1
            buckets[key][2] += amount
    return AdminReportDTO(
        from_at=_aware(from_at),
        to_at=_aware(to_at),
        vehicle_type_id=str(type_pk) if type_pk is not None else None,
        timezone="Asia/Shanghai",
        definitions=REPORT_DEFINITIONS,
        orders=orders_summary,
        payments=ReportPaymentSummary(succeeded_count=len(paid_rows), succeeded_total=_money(collected)),
        settlements=ReportSettlementSummary(
            income_total=_money(income),
            income_count=len(income_rows),
            refund_total=_money(abs(refund_signed)),
            refund_count=len(refund_rows),
            net_income=_money(income + refund_signed),
        ),
        daily=[
            ReportDailyPoint(
                date=d,
                orders_created=values[0],
                payments_succeeded=values[1],
                collected_total=_money(values[2]),
            )
            for d, values in buckets.items()
        ],
    )
