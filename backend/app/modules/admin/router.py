from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.dependencies import DB, Role, require
from app.core.http import Page, Result, error_responses, ok
from app.modules.admin import service as admin_service
from app.modules.admin.schemas import (
    AccountDetailDTO,
    AccountDTO,
    AccountStatus,
    AccountStatusChangeRequest,
    AccountStatusChangeResult,
    QualificationReviewCommand,
    QualificationReviewDTO,
    VehicleTypeDTO,
)
from app.modules.admin.service import rule_catalog
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverProfile
from app.modules.driver.schemas import MaterialType, QualificationSubmissionDTO, ReviewStatus
from app.modules.order.models import RideOrder

router = APIRouter(tags=["平台管理"], dependencies=[Depends(require(Role.ADMIN))])
admin_access = Depends(require(Role.ADMIN))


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
