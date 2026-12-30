from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy import func, select

from app.core.dependencies import DB, Role, require
from app.core.http import Page, Result, error_responses, ok
from app.modules.driver.models import DriverProfile

from .models import RideOrder
from .quote import create_quote
from .schemas import OrderStatus, OrderSummary, QuoteDTO, QuoteRequest

access = Depends(require(Role.DRIVER, Role.PASSENGER))
passenger_access = Depends(require(Role.PASSENGER))
router = APIRouter(tags=["订单与支付"])


@router.post(
    "/quotes",
    status_code=201,
    response_model=Result[QuoteDTO],
    responses=error_responses(409, 422, 503),
    summary="自主路线与历史均速费用报价",
)
def quote(request: Request, body: QuoteRequest, db: DB, account=passenger_access):
    return ok(request, create_quote(db, account.id, body))


@router.get(
    "/orders",
    responses=error_responses(422),
    response_model=Result[Page[OrderSummary]],
    summary="本人的订单列表",
)
def orders(
    request: Request,
    db: DB,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: OrderStatus | None = None,
    account=access,
):
    if account.role == Role.DRIVER:
        owner = RideOrder.driver_id.in_(select(DriverProfile.id).filter_by(account_id=account.id))
    else:
        owner = RideOrder.passenger_id == account.id
    query = select(RideOrder).where(owner)
    if status:
        query = query.where(RideOrder.status == status)
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    records = db.scalars(
        query.order_by(RideOrder.id.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    items = [
        OrderSummary(
            id=str(o.id),
            order_no=o.order_no,
            version=o.version,
            status=o.status,
            actual_fare=None if o.actual_fare is None else format(o.actual_fare, ".2f"),
        )
        for o in records
    ]
    return ok(request, Page[OrderSummary](items=items, page=page, page_size=page_size, total=total))
