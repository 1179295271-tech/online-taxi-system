from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import func, select

from app.common.contracts import IdempotencyKey, Identifier, Money
from app.core.dependencies import DB, Role, require
from app.core.http import Page, Result, error_responses, ok
from app.modules.admin import configuration, coupons, monitoring, tickets
from app.modules.admin import service as admin_service
from app.modules.admin.schemas import (
    AccountDetailDTO,
    AccountDTO,
    AccountStatus,
    AccountStatusChangeRequest,
    AccountStatusChangeResult,
    AdminCouponRequest,
    AdminOrderDTO,
    AdminReportDTO,
    AdminVehicleDTO,
    AppendTicketEventRequest,
    AvailablePromotionDTO,
    CouponCenter,
    CreateTicketRequest,
    PricingTrialRequest,
    PricingVersionCreateRequest,
    PricingVersionDTO,
    PromotionAdminDTO,
    PromotionPublishRequest,
    QualificationReviewCommand,
    QualificationReviewDTO,
    ResolveTicketRequest,
    TicketDTO,
    TicketEventDTO,
    TicketStatus,
    TicketType,
    VehicleChangeResult,
    VehicleRegisterRequest,
    VehicleRegisterResult,
    VehicleTypeChangeResult,
    VehicleTypeCreateRequest,
    VehicleTypeDTO,
    VehicleTypeUpdateRequest,
    VehicleUpdateRequest,
    WalletCoupon,
)
from app.modules.admin.service import rule_catalog
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverProfile
from app.modules.driver.schemas import MaterialType, QualificationSubmissionDTO, ReviewStatus
from app.modules.order.models import RideOrder
from app.modules.order.ports import Actor
from app.modules.order.schemas import FareDTO, OrderStatus, OrderType

router = APIRouter(tags=["平台管理"], dependencies=[Depends(require(Role.ADMIN))])
admin_access = Depends(require(Role.ADMIN))


def _actor(account: UserAccount) -> Actor:
    return Actor(account_id=str(account.id), role=account.role)


class Overview(BaseModel):
    passengers: int
    drivers: int
    online: int
    orders: int


@router.get("/admin/overview", response_model=Result[Overview], summary="运营概览")
def overview(request: Request, db: DB):
    return ok(
        request,
        Overview(
            passengers=db.scalar(select(func.count(UserAccount.id)).filter_by(role=Role.PASSENGER)),
            drivers=db.scalar(select(func.count(DriverProfile.id))),
            online=db.scalar(select(func.count(DriverProfile.id)).filter_by(online=True)),
            orders=db.scalar(select(func.count(RideOrder.id))),
        ),
    )


@router.get(
    "/admin/qualifications",
    responses=error_responses(422),
    response_model=Result[Page[QualificationSubmissionDTO]],
    summary="审核记录列表",
)
def list_qualifications(
    request: Request,
    db: DB,
    material_type: MaterialType | None = None,
    status: ReviewStatus | None = None,
    role: Role | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ok(
        request,
        admin_service.list_qualifications(
            db,
            material_type=material_type,
            status=status,
            role=role,
            page=page,
            page_size=page_size,
        ),
    )


@router.post(
    "/admin/qualifications/{submission_id}/claim",
    response_model=Result[QualificationSubmissionDTO],
    responses=error_responses(404, 409, 422),
    summary="受理待审材料",
)
def claim_qualification(request: Request, db: DB, submission_id: str, admin=admin_access):
    return ok(request, admin_service.claim_qualification(db, admin, submission_id))


@router.post(
    "/admin/qualifications",
    response_model=Result[QualificationReviewDTO],
    responses=error_responses(404, 409, 422),
    summary="审核材料版本",
)
def review_qualification(request: Request, db: DB, body: QualificationReviewCommand, admin=admin_access):
    return ok(request, admin_service.review_qualification(db, admin, body, request.state.trace_id))


@router.get(
    "/admin/accounts",
    responses=error_responses(422),
    response_model=Result[Page[AccountDTO]],
    summary="账户列表",
)
def list_accounts(
    request: Request,
    db: DB,
    keyword: str | None = None,
    role: Role | None = None,
    status: AccountStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ok(
        request,
        admin_service.list_accounts(
            db,
            keyword=keyword,
            role=role,
            status=status.value if status is not None else None,
            page=page,
            page_size=page_size,
        ),
    )


@router.get(
    "/admin/accounts/{id}",
    response_model=Result[AccountDetailDTO],
    responses=error_responses(404, 422),
    summary="账户详情",
)
def get_account(request: Request, db: DB, id: str):
    return ok(request, admin_service.get_account(db, id))


@router.patch(
    "/admin/accounts/{id}",
    response_model=Result[AccountStatusChangeResult],
    responses=error_responses(404, 409, 422),
    summary="账户启停",
)
def change_account_status(
    request: Request, db: DB, id: str, body: AccountStatusChangeRequest, admin=admin_access
):
    return ok(
        request,
        admin_service.change_account_status(db, admin, id, body, request.state.trace_id),
    )


catalog_router = APIRouter(tags=["公共目录"])
catalog_reader = Depends(require(Role.PASSENGER, Role.DRIVER))


@catalog_router.get(
    "/vehicle-types", response_model=Result[list[VehicleTypeDTO]], summary="可用车型目录"
)
def list_vehicle_types(request: Request, db: DB, account=catalog_reader):
    return ok(request, rule_catalog.vehicle_types(db))


# ---------------- C08 platform configuration: vehicle types, vehicles, pricing and promotions ----------------


@router.get(
    "/admin/vehicle-types",
    responses=error_responses(422),
    response_model=Result[Page[VehicleTypeDTO]],
    summary="管理车型列表",
)
def admin_vehicle_types(
    request: Request,
    db: DB,
    enabled: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ok(
        request,
        configuration.list_vehicle_types_admin(db, enabled=enabled, page=page, page_size=page_size),
    )


@router.post(
    "/admin/vehicle-types",
    status_code=201,
    responses=error_responses(409, 422),
    response_model=Result[VehicleTypeDTO],
    summary="新增车型",
)
def create_vehicle_type(request: Request, db: DB, body: VehicleTypeCreateRequest, admin=admin_access):
    return ok(request, configuration.create_vehicle_type(db, admin, body, request.state.trace_id))


@router.patch(
    "/admin/vehicle-types/{id}",
    responses=error_responses(404, 409, 422),
    response_model=Result[VehicleTypeChangeResult],
    summary="修改启停车型",
)
def update_vehicle_type(
    request: Request, db: DB, id: str, body: VehicleTypeUpdateRequest, admin=admin_access
):
    return ok(
        request,
        configuration.update_vehicle_type(db, admin, id, body, request.state.trace_id),
    )


@router.get(
    "/admin/vehicles",
    responses=error_responses(422),
    response_model=Result[Page[AdminVehicleDTO]],
    summary="车辆列表",
)
def admin_vehicles(
    request: Request,
    db: DB,
    driver_id: str | None = None,
    vehicle_type_id: str | None = None,
    approval_status: ReviewStatus | None = None,
    enabled: bool | None = None,
    keyword: str | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ok(
        request,
        configuration.list_vehicles_admin(
            db,
            driver_id=driver_id,
            vehicle_type_id=vehicle_type_id,
            approval_status=approval_status,
            enabled=enabled,
            keyword=keyword,
            page=page,
            page_size=page_size,
        ),
    )


@router.post(
    "/admin/vehicles",
    status_code=201,
    responses=error_responses(404, 409, 422),
    response_model=Result[VehicleRegisterResult],
    summary="登记车辆",
)
def register_vehicle(request: Request, db: DB, body: VehicleRegisterRequest, admin=admin_access):
    return ok(request, configuration.register_vehicle(db, admin, body, request.state.trace_id))


@router.patch(
    "/admin/vehicles/{id}",
    responses=error_responses(404, 409, 422),
    response_model=Result[VehicleChangeResult],
    summary="更新启停车辆",
)
def update_vehicle(request: Request, db: DB, id: str, body: VehicleUpdateRequest, admin=admin_access):
    return ok(request, configuration.update_vehicle(db, admin, id, body, request.state.trace_id))


@router.post(
    "/admin/pricing-versions/trial",
    responses=error_responses(422),
    response_model=Result[FareDTO],
    summary="试算计价规则",
)
def trial_pricing(request: Request, body: PricingTrialRequest):
    return ok(request, configuration.trial_pricing(body))


@router.post(
    "/admin/pricing-versions",
    status_code=201,
    responses=error_responses(409, 422),
    response_model=Result[PricingVersionDTO],
    summary="发布计价版本",
)
def create_pricing_version(
    request: Request, db: DB, body: PricingVersionCreateRequest, admin=admin_access
):
    return ok(request, configuration.create_pricing_version(db, admin, body, request.state.trace_id))


@router.get(
    "/admin/pricing-versions",
    responses=error_responses(422),
    response_model=Result[Page[PricingVersionDTO]],
    summary="查询计价版本",
)
def list_pricing_versions(
    request: Request,
    db: DB,
    vehicle_type_id: str | None = None,
    at: AwareDatetime | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ok(
        request,
        configuration.list_pricing_versions(
            db, vehicle_type_id=vehicle_type_id, at=at, page=page, page_size=page_size
        ),
    )


@router.post(
    "/admin/promotions",
    status_code=201,
    responses=error_responses(404, 409, 422),
    response_model=Result[PromotionAdminDTO],
    summary="发布优惠活动与版本",
)
def publish_promotion(request: Request, db: DB, body: PromotionPublishRequest, admin=admin_access):
    return ok(request, configuration.publish_promotion(db, admin, body, request.state.trace_id))


@router.get(
    "/admin/promotions",
    responses=error_responses(422),
    response_model=Result[Page[PromotionAdminDTO]],
    summary="查询活动核销",
)
def list_promotions(
    request: Request,
    db: DB,
    enabled: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ok(
        request,
        configuration.list_promotions_admin(db, enabled=enabled, page=page, page_size=page_size),
    )


promotion_router = APIRouter(tags=["公共目录"])
passenger_reader = Depends(require(Role.PASSENGER))


@promotion_router.get("/me/coupons", response_model=Result[CouponCenter], summary="本人领券中心")
def coupon_center(request: Request, db: DB, account=passenger_reader):
    return ok(request, coupons.center(db, account))


@promotion_router.post(
    "/me/coupons/daily", response_model=Result[WalletCoupon], summary="每日随机领取一张券"
)
def claim_daily(request: Request, db: DB, account=passenger_reader):
    return ok(request, coupons.issue_coupon(db, account))


@router.post(
    "/admin/coupons",
    response_model=Result[WalletCoupon],
    responses=error_responses(404, 409, 422),
    summary="向指定乘客发券",
)
def issue_passenger_coupon(
    request: Request,
    db: DB,
    body: AdminCouponRequest,
    key: Annotated[UUID, Header(alias="Idempotency-Key")],
    admin=admin_access,
):
    return ok(
        request,
        coupons.issue_coupon(
            db, None, admin=admin, body=body, request_id=key, trace_id=request.state.trace_id
        ),
    )


@promotion_router.get(
    "/promotions",
    responses=error_responses(422),
    response_model=Result[list[AvailablePromotionDTO]],
    summary="本人可用优惠目录",
)
def available_promotions(
    request: Request,
    db: DB,
    vehicle_type_id: Identifier,
    fare: Money,
    departure_at: AwareDatetime,
    account=passenger_reader,
):
    return ok(
        request,
        configuration.available_promotions(
            db, account, vehicle_type_id=vehicle_type_id, fare=fare, departure_at=departure_at
        ),
    )


# ---------------- C07 service tickets: passengers/drivers and admin handling ----------------


@router.get(
    "/admin/tickets",
    responses=error_responses(422),
    response_model=Result[Page[TicketDTO]],
    summary="管理工单列表",
)
def list_admin_tickets(
    request: Request,
    db: DB,
    order_id: str | None = None,
    ticket_type: TicketType | None = None,
    status: TicketStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    admin=admin_access,
):
    return ok(
        request,
        tickets.list_tickets(
            db,
            _actor(admin),
            order_id=order_id,
            ticket_type=ticket_type,
            status=status,
            page=page,
            page_size=page_size,
        ),
    )


@router.post(
    "/admin/tickets/{id}/resolve",
    responses=error_responses(404, 409, 422),
    response_model=Result[TicketDTO],
    summary="工单处理",
)
def resolve_ticket(
    request: Request,
    db: DB,
    id: str,
    body: ResolveTicketRequest,
    key: Annotated[IdempotencyKey | None, Header(alias="Idempotency-Key")] = None,
    admin=admin_access,
):
    return ok(
        request,
        tickets.resolve(db, _actor(admin), id, body, key or "", trace_id=request.state.trace_id),
    )


ticket_router = APIRouter(tags=["服务工单"])
ticket_access = Depends(require(Role.PASSENGER, Role.DRIVER))
ticket_any = Depends(require(Role.PASSENGER, Role.DRIVER, Role.ADMIN))


@ticket_router.post(
    "/tickets",
    status_code=201,
    responses=error_responses(404, 409, 422),
    response_model=Result[TicketDTO],
    summary="提交投诉、申诉或已支付订单退款申请",
)
def create_ticket(request: Request, db: DB, body: CreateTicketRequest, account=ticket_access):
    return ok(request, tickets.create(db, _actor(account), body))


@ticket_router.get(
    "/tickets",
    responses=error_responses(422),
    response_model=Result[Page[TicketDTO]],
    summary="查看本人工单",
)
def list_own_tickets(
    request: Request,
    db: DB,
    order_id: str | None = None,
    ticket_type: TicketType | None = None,
    status: TicketStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    account=ticket_access,
):
    return ok(
        request,
        tickets.list_tickets(
            db,
            _actor(account),
            order_id=order_id,
            ticket_type=ticket_type,
            status=status,
            own_only=True,
            page=page,
            page_size=page_size,
        ),
    )


@ticket_router.get(
    "/tickets/{id}",
    responses=error_responses(404, 422),
    response_model=Result[TicketDTO],
    summary="工单详情",
)
def get_ticket(request: Request, db: DB, id: str, account=ticket_any):
    return ok(request, tickets.get_ticket(db, _actor(account), id))


@ticket_router.post(
    "/tickets/{id}/events",
    status_code=201,
    responses=error_responses(404, 409, 422),
    response_model=Result[TicketEventDTO],
    summary="补充工单证据",
)
def append_ticket_event(
    request: Request,
    db: DB,
    id: str,
    body: AppendTicketEventRequest,
    account=ticket_any,
):
    return ok(request, tickets.append(db, _actor(account), id, body))


# ---------------- C09 admin order monitoring and operation reports ----------------


@router.get(
    "/admin/orders",
    responses=error_responses(422),
    response_model=Result[Page[AdminOrderDTO]],
    summary="后台订单监控",
)
def admin_orders(
    request: Request,
    db: DB,
    from_at: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to_at: Annotated[AwareDatetime | None, Query(alias="to")] = None,
    status: OrderStatus | None = None,
    order_type: OrderType | None = None,
    order_no: str | None = None,
    order_id: str | None = None,
    abnormal: bool | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    return ok(
        request,
        monitoring.list_admin_orders(
            db,
            from_at=from_at,
            to_at=to_at,
            status=status,
            order_type=order_type,
            order_no=order_no,
            order_id=order_id,
            abnormal=abnormal,
            page=page,
            page_size=page_size,
        ),
    )


@router.get(
    "/admin/reports",
    responses=error_responses(422),
    response_model=Result[AdminReportDTO],
    summary="运营统计报表",
)
def admin_reports(
    request: Request,
    db: DB,
    from_at: Annotated[AwareDatetime, Query(alias="from")],
    to_at: Annotated[AwareDatetime, Query(alias="to")],
    vehicle_type_id: Identifier | None = None,
):
    return ok(
        request,
        monitoring.admin_report(db, from_at=from_at, to_at=to_at, vehicle_type_id=vehicle_type_id),
    )
