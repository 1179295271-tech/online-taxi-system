"""Route, ETA and dispatch contracts. No algorithm is executed by these models."""

from enum import StrEnum

from pydantic import AwareDatetime, Field, model_validator

from app.common.contracts import ContractModel, Identifier, NonNegativeNumber


class CoordinateSystem(StrEnum):
    GCJ02 = "GCJ02"
    WGS84 = "WGS84"


class PointDTO(ContractModel):
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False, strict=True)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False, strict=True)
    coord_system: CoordinateSystem


class PlaceDTO(PointDTO):
    name: str = Field(min_length=1, max_length=100)
    node_id: Identifier | None = None


class RouteSource(StrEnum):
    SELF_DIJKSTRA = "SELF_DIJKSTRA"
    AMAP = "AMAP"


class SegmentType(StrEnum):
    PICKUP = "PICKUP"
    SERVICE = "SERVICE"


class RouteDTO(ContractModel):
    source: RouteSource
    network_version: str | None
    from_node_id: Identifier | None
    to_node_id: Identifier | None
    edge_ids: list[Identifier]
    polyline: list[PointDTO]
    distance_m: NonNegativeNumber

    @model_validator(mode="after")
    def autonomous_version(self):
        if self.source == RouteSource.SELF_DIJKSTRA and (
            not self.network_version or not self.from_node_id or not self.to_node_id
        ):
            raise ValueError("SELF_DIJKSTRA requires a network version and endpoint nodes")
        return self


class EtaMethod(StrEnum):
    JOURNEY_SPEED = "JOURNEY_SPEED"
    JOURNEY_TRAFFIC = "JOURNEY_TRAFFIC"
    AMAP = "AMAP"
    RF = "RF"
    HISTORICAL = "HISTORICAL"
    UNAVAILABLE = "UNAVAILABLE"


class EtaDTO(ContractModel):
    segment_type: SegmentType
    duration_s: NonNegativeNumber | None
    estimated_arrival_at: AwareDatetime | None
    method: EtaMethod
    model_version: str | None
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def prediction_basis(self):
        if self.method == EtaMethod.UNAVAILABLE:
            if any(
                v is not None for v in (self.duration_s, self.estimated_arrival_at, self.model_version)
            ):
                raise ValueError("UNAVAILABLE has no duration, arrival or model version")
        elif self.duration_s is None or self.estimated_arrival_at is None:
            raise ValueError("An available prediction requires duration and arrival")
        if self.method == EtaMethod.RF and not self.model_version:
            raise ValueError("RF requires a model version")
        if self.method == EtaMethod.HISTORICAL and self.model_version is not None:
            raise ValueError("Historical fallback does not report an RF model version")
        if self.method == EtaMethod.AMAP and self.model_version is not None:
            raise ValueError("AMap provider duration does not report an RF model version")
        return self


class MatchedPair(ContractModel):
    order_id: Identifier
    driver_id: Identifier
    cost: float = Field(ge=0, le=1, allow_inf_nan=False, strict=True)
    pickup_route: RouteDTO
    pickup_eta: EtaDTO

    @model_validator(mode="after")
    def pickup_segment(self):
        if self.pickup_eta.segment_type != SegmentType.PICKUP:
            raise ValueError("Dispatch needs pickup ETA")
        if self.pickup_eta.method == EtaMethod.UNAVAILABLE:
            raise ValueError("Dispatch cannot use unavailable ETA")
        return self


class UnmatchedOrder(ContractModel):
    order_id: Identifier
    reason: str = Field(min_length=1, max_length=100)


class DispatchResult(ContractModel):
    algorithm_version: str = Field(min_length=1, max_length=64)
    matches: list[MatchedPair]
    unmatched: list[UnmatchedOrder]
    calculated_at: AwareDatetime

    @model_validator(mode="after")
    def one_to_one(self):
        orders = [p.order_id for p in self.matches] + [p.order_id for p in self.unmatched]
        drivers = [p.driver_id for p in self.matches]
        if len(orders) != len(set(orders)) or len(drivers) != len(set(drivers)):
            raise ValueError("Dispatch must be one-to-one with disjoint unmatched orders")
        return self
