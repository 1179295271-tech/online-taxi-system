from typing import Literal

from pydantic import AwareDatetime, Field

from app.common.contracts import ContractModel, NonNegativeNumber
from app.modules.intelligent.schemas import PointDTO


class MapPoint(PointDTO):
    coord_system: Literal["GCJ02"]


class MapCandidate(MapPoint):
    name: str = Field(min_length=1, max_length=100)
    address: str | None
    source: Literal["AMAP"]


class MapCity(MapPoint):
    name: str
    province: str
    adcode: str


class MapAddress(MapPoint):
    address: str | None
    source: Literal["AMAP"]


class ReferenceDriving(ContractModel):
    source: Literal["AMAP"]
    polyline: list[MapPoint] = Field(min_length=2)
    distance_m: NonNegativeNumber
    duration_s: NonNegativeNumber
    updated_at: AwareDatetime
