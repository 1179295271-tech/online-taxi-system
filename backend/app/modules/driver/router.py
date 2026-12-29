from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.core.dependencies import DB, Role, require
from app.core.http import BusinessError, Result, error_responses, ok

from .models import DriverProfile, Vehicle

access = Depends(require(Role.DRIVER))
router = APIRouter(tags=["司机业务"])


class DriverInfo(BaseModel):
    qualification_status: str
    online: bool
    vehicles: list[str]


@router.get(
    "/drivers/me",
    responses=error_responses(404),
    response_model=Result[DriverInfo],
    summary="我的出车信息",
)
def driver_info(request: Request, db: DB, account=access):
    profile = db.scalar(select(DriverProfile).filter_by(account_id=account.id))
    if not profile:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "暂无司机档案")
    plates = db.scalars(select(Vehicle.plate_no).filter_by(driver_id=profile.id, enabled=True))
    return ok(
        request,
        DriverInfo(
            qualification_status=profile.qualification_status,
            online=profile.online,
            vehicles=list(plates),
        ),
    )
