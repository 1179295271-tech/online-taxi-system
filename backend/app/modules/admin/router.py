from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import func, select

from app.core.dependencies import DB, Role, require
from app.core.http import Result, ok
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
