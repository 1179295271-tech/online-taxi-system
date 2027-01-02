from typing import Annotated, Literal

from fastapi import APIRouter, Query, Request
from pydantic import AwareDatetime

from app.core.dependencies import DB, Role, User, require
from app.core.http import Page, Result, error_responses, ok
from app.modules.driver import income as income_service
from app.modules.driver import service, workspace
from app.modules.driver.schemas import (
    DriverIncomeDTO,
    DriverProfileDTO,
    HallOrderSummary,
    LocationAcceptedDTO,
    LocationUploadRequest,
    MaterialType,
    OnlineRequest,
    OnlineStatusDTO,
    QualificationSubmissionDTO,
    ReviewStatus,
    SubmitMaterialsRequest,
)
from app.modules.intelligent.schemas import PointDTO

router = APIRouter(tags=["司机业务"])
driver_role = require(Role.DRIVER)


@router.get(
    "/drivers/me/workspace",
    responses=error_responses(404, 409, 422),
    response_model=Result[workspace.DriverWorkspace],
    summary="本人真实定位、场景归属与当前行程",
)
def driver_workspace(request: Request, db: DB, user: User):
    driver_role(user)
    return ok(request, workspace.workspace(db, user))


@router.get(
    "/map/nearby-vehicles",
    responses=error_responses(422),
    response_model=Result[workspace.NearbyFleet],
    summary="附近真实空闲车辆，排除模拟场景和过期定位",
)
def nearby_vehicles(
    request: Request,
    db: DB,
    user: User,
    longitude: Annotated[float, Query(ge=73, le=136)],
    latitude: Annotated[float, Query(ge=18, le=54)],
):
    require(Role.PASSENGER)(user)
    from datetime import UTC, datetime

    from app.modules.intelligent import experience_fleet

    origin = PointDTO(longitude=longitude, latitude=latitude, coord_system="GCJ02")
    if experience_fleet.enabled(user.account.id):
        now = datetime.now(UTC)
        return ok(
            request,
            workspace.NearbyFleet(
                vehicles=[],
                radius_m=1000,
                updated_at=now.isoformat(),
                experience=experience_fleet.preview(db, origin, now.timestamp()),
            ),
        )
    return ok(request, workspace.nearby(db, origin))


@router.get(
    "/drivers/me",
    responses=error_responses(404),
    response_model=Result[DriverProfileDTO],
    summary="司机档案与审核摘要",
)
def driver_info(request: Request, db: DB, user: User):
    driver_role(user)
    return ok(request, service.build_profile(db, user))


@router.post(
    "/drivers/me/materials",
    status_code=201,
    responses=error_responses(404, 409, 422),
    response_model=Result[QualificationSubmissionDTO],
    summary="提交驾驶证或车辆材料",
)
def submit_materials(request: Request, db: DB, user: User, body: SubmitMaterialsRequest):
    driver_role(user)
    return ok(request, service.submit_materials(db, user, body))


@router.get(
    "/drivers/me/materials",
    responses=error_responses(422),
    response_model=Result[Page[QualificationSubmissionDTO]],
    summary="查询本人审核材料",
)
def list_materials(
    request: Request,
    db: DB,
    user: User,
    material_type: MaterialType | None = None,
    status: ReviewStatus | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    driver_role(user)
    return ok(
        request,
        service.list_materials(
            db, user, material_type=material_type, status=status, page=page, page_size=page_size
        ),
    )


@router.post(
    "/drivers/me/online",
    responses=error_responses(404, 409, 422),
    response_model=Result[OnlineStatusDTO],
    summary="出车或收车",
)
def set_online(request: Request, db: DB, user: User, body: OnlineRequest):
    driver_role(user)
    return ok(request, service.set_online(db, user, body))


@router.get(
    "/drivers/me/hall",
    responses=error_responses(409, 422),
    response_model=Result[Page[HallOrderSummary]],
    summary="接单大厅（可抢订单）",
)
def hall(
    request: Request,
    db: DB,
    user: User,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
):
    driver_role(user)
    return ok(request, service.hall(db, user, page=page, page_size=page_size))


@router.post(
    "/drivers/me/locations",
    responses=error_responses(404, 409, 422),
    response_model=Result[LocationAcceptedDTO],
    summary="上传司机位置",
)
def upload_location(request: Request, db: DB, user: User, body: LocationUploadRequest):
    driver_role(user)
    return ok(request, service.record_location(db, user, body))


@router.get(
    "/drivers/me/income",
    responses=error_responses(404, 422),
    response_model=Result[DriverIncomeDTO],
    summary="司机收入汇总与结算流水",
)
def driver_income(
    request: Request,
    db: DB,
    user: User,
    from_at: Annotated[AwareDatetime | None, Query(alias="from")] = None,
    to_at: Annotated[AwareDatetime | None, Query(alias="to")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
    mode: Literal["REAL", "SIMULATION", "ALL"] = "REAL",
):
    account = driver_role(user)
    return ok(
        request,
        income_service.driver_income(
            db, account, from_at=from_at, to_at=to_at, page=page, page_size=page_size, mode=mode
        ),
    )
