from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.dependencies import DB, Role, require
from app.core.http import Result, ok
from app.modules.admin.schemas import VehicleTypeDTO
from app.modules.admin.service import rule_catalog
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverProfile
from app.modules.order.models import RideOrder

router = APIRouter(tags=["平台管理"], dependencies=[Depends(require(Role.ADMIN))])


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


catalog_router = APIRouter(tags=["公共目录"])
catalog_reader = Depends(require(Role.PASSENGER, Role.DRIVER))


@catalog_router.get(
    "/vehicle-types", response_model=Result[list[VehicleTypeDTO]], summary="可用车型目录"
)
def list_vehicle_types(request: Request, db: DB, account=catalog_reader):
    return ok(request, rule_catalog.vehicle_types(db))
