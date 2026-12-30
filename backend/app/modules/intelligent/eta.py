"""D02 traceable historical mean-speed fallback; RF is introduced in D11."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pydantic import AwareDatetime, Field, ValidationError, model_validator

from app.common.contracts import ContractModel

from .schemas import EtaDTO, EtaMethod, RouteDTO, SegmentType


class HistoricalBasis(ContractModel):
    version: str = Field(min_length=1, max_length=64)
    source: str = Field(min_length=1, max_length=200)
    synthetic: bool
    sample_count: int = Field(gt=0, strict=True)
    observed_until: AwareDatetime
    valid_until: AwareDatetime
    distance_m: Decimal = Field(gt=0, allow_inf_nan=False)
    duration_s: Decimal = Field(gt=0, allow_inf_nan=False)

    @model_validator(mode="after")
    def valid_window(self):
        if self.valid_until <= self.observed_until:
            raise ValueError("Historical basis expires after the observations")
        return self


class EtaService:
    def __init__(self, network_version: str, basis: HistoricalBasis | None):
        self.network_version = network_version
        self.basis = basis

    @classmethod
    def from_history(cls, version: str, raw: dict | None, *, production: bool) -> "EtaService":
        try:
            basis = HistoricalBasis.model_validate(raw) if raw else None
        except ValidationError:
            basis = None
        if production and basis and basis.synthetic:
            basis = None
        return cls(version, basis)

    def predict(self, route: RouteDTO, departure_at: datetime, segment: SegmentType) -> EtaDTO:
        if departure_at.tzinfo is None:
            raise ValueError("Departure must have a timezone")
        now = datetime.now(UTC)
        duration = None
        if route.network_version == self.network_version:
            if route.distance_m == 0:
                duration = Decimal(0)
            elif (
                self.basis
                and self.basis.observed_until <= min(now, departure_at)
                and (self.basis.valid_until > max(now, departure_at))
            ):
                duration = (
                    Decimal(str(route.distance_m)) * self.basis.duration_s / self.basis.distance_m
                ).quantize(Decimal("0.001"))
        return EtaDTO(
            segment_type=segment,
            duration_s=None if duration is None else float(duration),
            estimated_arrival_at=None
            if duration is None
            else departure_at + timedelta(seconds=float(duration)),
            method=EtaMethod.UNAVAILABLE if duration is None else EtaMethod.HISTORICAL,
            model_version=None,
            updated_at=now,
        )
