from enum import StrEnum

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel

from app.core.dependencies import Role, require
from app.core.http import BusinessError, Result, ok

router = APIRouter(tags=["智能服务"], dependencies=[Depends(require(Role.PASSENGER))])


class Place(StrEnum):
    GATE = "北门"
    LIBRARY = "图书馆"
    GYM = "体育馆"


class Preview(BaseModel):
    distance_m: int
    duration_s: int
    estimated_fare: str
    simulated: bool = True


samples = {
    frozenset([Place.GATE, Place.LIBRARY]): Preview(
        distance_m=1200, duration_s=300, estimated_fare="8.00"
    ),
    frozenset([Place.GATE, Place.GYM]): Preview(distance_m=2400, duration_s=660, estimated_fare="8.30"),
    frozenset([Place.LIBRARY, Place.GYM]): Preview(
        distance_m=1600, duration_s=420, estimated_fare="8.00"
    ),
}


@router.get(
    "/demo/route", response_model=Result[Preview], summary="模拟路线预览（仅开发，不生成可下单报价）"
)
def preview(request: Request, origin: Place, destination: Place):
    if origin == destination:
        raise BusinessError(422, "INVALID_ARGUMENT", "请选择不同的起点和终点")
    return ok(request, samples[frozenset([origin, destination])])
