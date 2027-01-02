from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import AwareDatetime
from starlette.concurrency import run_in_threadpool

from app.common.contracts import IdempotencyKey, Identifier
from app.core.dependencies import DB, Role, User, require
from app.core.http import BusinessError, Page, Result, error_responses, ok
from app.integrations.payment.adapter import get_payment_port

from . import payment, refund, schedule, service, trip
from .driving_quote import driving_quote
from .ports import PaymentPort
from .quote import create_quote
from .read import get_order, list_orders
from .schemas import (
    AcceptOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    CreatePaymentRequest,
    OrderCommand,
    OrderDTO,
    OrderStatus,
    OrderSummary,
    OrderType,
    PaymentDTO,
    QuoteDTO,
    QuoteRequest,
    RefundDTO,
    RefundRequest,
    RejectOfferRequest,
    StartOrderRequest,
)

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


@router.post(
    "/quotes/driving",
    status_code=201,
    response_model=Result[QuoteDTO],
    responses=error_responses(403, 409, 422, 503),
    summary="高德实际道路报价，供常规即时和预约下单",
)
def road_quote(request: Request, body: QuoteRequest, db: DB, account=passenger_access):
    return ok(request, driving_quote(db, account.id, body))


Key = Annotated[IdempotencyKey, Header(alias="Idempotency-Key")]


@router.get(
    "/orders",
    responses=error_responses(422),
    response_model=Result[Page[OrderSummary]],
    summary="本人的订单列表，按创建时间范围筛选",
)
def orders(
    request: Request,
    db: DB,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: OrderStatus | None = None,
    order_type: OrderType | None = None,
    from_at: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to_at: Annotated[AwareDatetime | None, Query(alias="to")] = None,
    mode: Literal["REAL", "SIMULATION", "ALL"] = "REAL",
    account=access,
):
    return ok(
        request,
        list_orders(
            db,
            account,
            page=page,
            page_size=page_size,
            status=status,
            order_type=order_type,
            from_at=from_at,
            to_at=to_at,
            mode=mode,
        ),
    )


@router.post(
    "/orders",
    status_code=201,
    response_model=Result[OrderDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="使用有效报价创建即时或预约订单",
)
def create_order(request: Request, db: DB, user: User, body: CreateOrderRequest, key: Key):
    return ok(request, service.create(db, user, body, key))


@router.get(
    "/orders/{id}",
    response_model=Result[OrderDTO],
    responses=error_responses(403, 404, 422),
    summary="本人司乘或管理员查询订单详情",
)
def order_detail(request: Request, db: DB, user: User, id: Identifier):
    return ok(request, get_order(db, user.account, id))


@router.post(
    "/orders/{id}/cancel",
    response_model=Result[OrderDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="乘客本人或管理员在开始前取消",
)
def cancel_order(
    request: Request, db: DB, user: User, id: Identifier, body: CancelOrderRequest, key: Key
):
    return ok(request, service.cancel(db, user, id, body, key))


@router.post(
    "/orders/{id}/accept",
    response_model=Result[OrderDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="合格司机唯一接单",
)
def accept_order(
    request: Request, db: DB, user: User, id: Identifier, body: AcceptOrderRequest, key: Key
):
    return ok(request, service.accept(db, user, id, body, key))


@router.post(
    "/offers/{id}/reject",
    response_model=Result[OrderDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="本人拒绝有效指派并重新派单",
)
def reject_offer(
    request: Request, db: DB, user: User, id: Identifier, body: RejectOfferRequest, key: Key
):
    return ok(request, schedule.reject(db, user, id, body, key))


@router.post(
    "/orders/{id}/arrive",
    response_model=Result[OrderDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="履约司机到达上车点",
)
def arrive_order(request: Request, db: DB, user: User, id: Identifier, body: OrderCommand, key: Key):
    return ok(request, trip.arrive(db, user, id, body, key))


@router.post(
    "/orders/{id}/start",
    response_model=Result[OrderDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="履约司机开始载客",
)
def start_order(request: Request, db: DB, user: User, id: Identifier, body: StartOrderRequest, key: Key):
    return ok(request, trip.start(db, user, id, body, key))


@router.post(
    "/orders/{id}/end",
    response_model=Result[OrderDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="冻结实际账单或返回待核查结果",
)
def end_order(request: Request, db: DB, user: User, id: Identifier, body: OrderCommand, key: Key):
    return ok(request, trip.end(db, user, id, body, key))


def available_payment_port() -> PaymentPort | None:
    try:
        return get_payment_port()
    except BusinessError as exc:
        if exc.status == 503:
            return None
        raise


PaymentChannel = Annotated[PaymentPort | None, Depends(available_payment_port)]


@router.post(
    "/admin/refunds",
    status_code=201,
    response_model=Result[RefundDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="执行工单批准的退款",
)
def refund_payment(
    request: Request, db: DB, user: User, body: RefundRequest, key: Key, port: PaymentChannel
):
    return ok(request, refund.initiate(db, user, body, key, port, trace_id=request.state.trace_id))


@router.get(
    "/admin/refunds/{id}",
    response_model=Result[RefundDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="管理员查询并核实原退款结果",
)
def get_refund(request: Request, db: DB, user: User, id: Identifier, port: PaymentChannel):
    if user.account.role != Role.ADMIN:
        raise BusinessError(403, "FORBIDDEN", "仅管理员可查询退款")
    return ok(request, refund.reconcile(db, service.pk(db, id), port))


@router.post(
    "/orders/{id}/payments",
    status_code=201,
    response_model=Result[PaymentDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="发起冻结账单的支付",
)
def pay_order(
    request: Request,
    db: DB,
    user: User,
    id: Identifier,
    body: CreatePaymentRequest,
    key: Key,
    port: PaymentChannel,
):
    return ok(request, payment.initiate(db, user, id, body, key, port))


@router.get(
    "/payments/{id}",
    response_model=Result[PaymentDTO],
    responses=error_responses(403, 404, 409, 422, 503),
    summary="授权查询并核实原支付结果",
)
def read_payment(request: Request, db: DB, user: User, id: Identifier, port: PaymentChannel):
    return ok(request, payment.get(db, user, id, port))


@router.post(
    "/payment-notifications/{provider}",
    response_model=Result[bool],
    responses=error_responses(403, 404, 409, 413, 422, 503),
    summary="核验渠道原始通知并唯一结算",
)
async def payment_notification(request: Request, db: DB, provider: str, port: PaymentChannel):
    if provider != "TEST":
        raise BusinessError(422, "UNSUPPORTED_CHANNEL", "不支持的通知渠道")
    if port is None:
        raise BusinessError(503, "PROVIDER_UNAVAILABLE", "支付通知验证渠道不可用")
    if len(request.headers.getlist("x-test-payment-signature")) != 1:
        raise BusinessError(403, "INVALID_PAYMENT_NOTIFICATION", "渠道通知来源校验失败")
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 8192:
            raise BusinessError(413, "INVALID_ARGUMENT", "通知正文过大")
    result = await run_in_threadpool(port.verify_notification, bytes(raw), dict(request.headers))
    await run_in_threadpool(payment.notification, db, provider, result)
    return ok(request, True)
