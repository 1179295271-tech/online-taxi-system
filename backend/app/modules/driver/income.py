"""C06 driver income read: summaries and entries from settled facts (D05/D08).

收入口径与支付结算一致：只读 settlement_entry，不重算费用，不改写流水。
`occurred_at` 按左闭右开区间 [from, to) 过滤，未给区间时返回全部历史。
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.http import BusinessError, Page
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverProfile
from app.modules.driver.schemas import (
    DriverIncomeDTO,
    IncomeEntryDTO,
    IncomeSummaryDTO,
)
from app.modules.intelligent.models import CityScenario, RouteQuote
from app.modules.order.models import RideOrder, SettlementEntry


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _naive(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None)


def _money(value: Decimal) -> str:
    return f"{value:.2f}"


def driver_income(
    db: Session,
    account: UserAccount,
    *,
    from_at: datetime | None = None,
    to_at: datetime | None = None,
    page: int = 1,
    page_size: int = 20,
    mode: str = "REAL",
) -> DriverIncomeDTO:
    if from_at is not None and to_at is not None and from_at >= to_at:
        raise BusinessError(422, "INVALID_ARGUMENT", "时间区间须满足 from < to")
    profile = db.scalar(select(DriverProfile).filter_by(account_id=account.id))
    if profile is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "暂无司机档案")
    conditions = [SettlementEntry.driver_id == profile.id]
    scene_orders = (
        select(RideOrder.id)
        .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
        .where(RouteQuote.network_id.in_(select(CityScenario.network_id)))
    )
    if mode != "ALL":
        conditions.append(
            SettlementEntry.order_id.in_(scene_orders)
            if mode == "SIMULATION"
            else ~SettlementEntry.order_id.in_(scene_orders)
        )
    if from_at is not None:
        conditions.append(SettlementEntry.occurred_at >= _naive(from_at))
    if to_at is not None:
        conditions.append(SettlementEntry.occurred_at < _naive(to_at))
    total_sum = func.coalesce(func.sum(SettlementEntry.amount), 0)
    income = db.scalar(select(total_sum).where(*conditions, SettlementEntry.entry_type == "INCOME"))
    refund = db.scalar(select(total_sum).where(*conditions, SettlementEntry.entry_type == "REFUND"))
    net = db.scalar(select(total_sum).where(*conditions))
    count = db.scalar(select(func.count(SettlementEntry.id)).where(*conditions)) or 0
    rows = db.execute(
        select(SettlementEntry, RideOrder.order_no)
        .join(RideOrder, RideOrder.id == SettlementEntry.order_id)
        .where(*conditions)
        .order_by(SettlementEntry.occurred_at.desc(), SettlementEntry.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    entries = Page[IncomeEntryDTO](
        items=[
            IncomeEntryDTO(
                id=str(entry.id),
                order_id=str(entry.order_id),
                order_no=order_no,
                entry_type=entry.entry_type,
                amount=_money(entry.amount),
                occurred_at=_aware(entry.occurred_at),
            )
            for entry, order_no in rows
        ],
        page=page,
        page_size=page_size,
        total=count,
    )
    return DriverIncomeDTO(
        from_at=_aware(from_at),
        to_at=_aware(to_at),
        summary=IncomeSummaryDTO(
            total_income=_money(income),
            total_refund=_money(abs(refund)),
            net_income=_money(net),
            entry_count=count,
        ),
        entries=entries,
    )
