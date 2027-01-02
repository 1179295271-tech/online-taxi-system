from typing import Literal

from pydantic import AwareDatetime, Field

from app.common.contracts import ContractModel, Identifier
from app.modules.order.schemas import OrderDTO

from .schemas import PlaceDTO, PointDTO, RouteDTO


class JourneyStep(ContractModel):
    boarding_code: str | None = Field(default=None, pattern=r"^[0-9]{4}$")
    order_id: Identifier
    expected_version: int = Field(ge=1, strict=True)
    expected_revision: int = Field(ge=0, strict=True)
    action: Literal["PREPARE", "MOVE", "PAUSE", "ARRIVE", "START", "END"]


class JourneyDTO(ContractModel):
    order: OrderDTO
    revision: int
    phase: Literal["PICKUP", "SERVICE"] | None
    route: RouteDTO | None
    travelled_path: list[PointDTO] = Field(default_factory=list)
    travelled_m: float
    target_m: float
    total_m: float
    moving: bool
    updated_at: AwareDatetime | None
    speed_m_s: float = 12.0
    simulated: Literal[True] = True
    message: str


class CityCreate(ContractModel):
    city: str = Field(min_length=1, max_length=40)
    center: PointDTO
    drivers: int = Field(default=0, ge=0, le=20, strict=True)
    seed: int = Field(default=42, ge=0, le=2**31 - 1, strict=True)
    mode: Literal["PLATFORM", "HALL"] = "PLATFORM"
    automatic: bool = False


class CityDriver(ContractModel):
    id: Identifier
    name: str
    plate: str
    rating: float
    position: PointDTO
    state: Literal["OFFLINE", "IDLE", "OFFERED", "BUSY"]
    simulated: bool
    controllable: bool
    order_id: Identifier | None = None
    pickup_m: float | None = None
    pickup_s: float | None = None
    cost: float | None = None
    preference: Literal["PLATFORM", "HALL"] = "PLATFORM"
    vehicle_type_id: Identifier | None = None


class CityTrace(ContractModel):
    at: str
    title: str
    detail: str


class CityState(ContractModel):
    paired_experience: bool = False
    id: str
    city: str
    center: PointDTO
    mode: Literal["PLATFORM", "HALL"]
    network_version: str
    vehicle_type_id: Identifier
    vehicle_type_ids: list[Identifier] = Field(default_factory=list)
    stops: list[PlaceDTO]
    drivers: list[CityDriver]
    orders: list[OrderDTO]
    trace: list[CityTrace]
    algorithm: str = "D09_HUNGARIAN_V1"
    synthetic: Literal[True] = True
    automatic: bool = False


class CityAutomatic(ContractModel):
    automatic: bool


class CityMode(ContractModel):
    mode: Literal["PLATFORM", "HALL"]


class CityRespond(ContractModel):
    driver_id: Identifier
    order_id: Identifier
    action: Literal["ACCEPT", "REJECT"]
    expected_version: int = Field(ge=1, strict=True)


class CityJoin(ContractModel):
    scenario_id: str = Field(pattern=r"^[a-f0-9]{32}$")


class MapCapabilities(ContractModel):
    amap_configured: bool
    city_simulation: bool
    message: str


class CityCenter(PointDTO):
    name: str
    adcode: str | None = None
    source: Literal["AMAP"] = "AMAP"
