"""D11 versioned RF with D02 historical mean-speed and unavailable fallbacks."""

import logging
import math
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pydantic import AwareDatetime, Field, ValidationError, model_validator

from app.common.contracts import ContractModel
from app.core.config import settings

from .features import digest, network_snapshot
from .forest import load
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
    def __init__(
        self, network_version: str, basis: HistoricalBasis | None, *, network_sha256: str | None = None
    ):
        self.network_version = network_version
        self.basis = basis
        self.network_sha256 = network_sha256
        self.model_synthetic = False

    @classmethod
    def from_db(cls, db, network_version: str, basis: HistoricalBasis | None):
        if settings.app_env == "production" and basis and basis.synthetic:
            basis = None
        fingerprint = None
        if settings.eta_model_manifest and settings.eta_model_sha256:
            try:
                fingerprint = digest(network_snapshot(db, network_version))
            except (ValueError, TypeError, KeyError):
                logging.getLogger(__name__).warning(
                    "ETA road feature snapshot unavailable; using fallback"
                )
        return cls(network_version, basis, network_sha256=fingerprint)

    @classmethod
    def from_history(cls, version: str, raw: dict | None, *, production: bool, db=None) -> "EtaService":
        try:
            basis = HistoricalBasis.model_validate(raw) if raw else None
        except ValidationError:
            basis = None
        if production and basis and basis.synthetic:
            basis = None
        return cls.from_db(db, version, basis) if db is not None else cls(version, basis)

    def predict(self, route: RouteDTO, departure_at: datetime, segment: SegmentType) -> EtaDTO:
        if departure_at.tzinfo is None:
            raise ValueError("Departure must have a timezone")
        now = datetime.now(UTC)
        self.model_synthetic = False
        duration = None
        method, model_version = EtaMethod.HISTORICAL, None
        if route.network_version == self.network_version:
            if route.distance_m == 0:
                duration = Decimal(0)
            elif settings.eta_model_manifest and settings.eta_model_sha256 and self.network_sha256:
                try:
                    model = load(settings.eta_model_manifest, settings.eta_model_sha256)
                    predicted = model.predict(
                        route,
                        departure_at,
                        segment,
                        now=now,
                        network_sha256=self.network_sha256,
                        production=settings.app_env == "production",
                    )
                    if not math.isfinite(predicted) or not 0 <= predicted <= 7 * 86400:
                        raise ValueError("Invalid RF duration")
                    duration = Decimal(str(predicted)).quantize(Decimal("0.001"))
                    method, model_version = EtaMethod.RF, model.manifest["model_version"]
                    self.model_synthetic = model.manifest["synthetic"]
                except (
                    OSError,
                    ValueError,
                    TypeError,
                    KeyError,
                    IndexError,
                    ArithmeticError,
                    RecursionError,
                ):
                    # A missing/invalid local artifact must not turn a usable route into a 500.
                    logging.getLogger(__name__).warning("RF ETA unavailable; using historical fallback")
            if duration is None and (
                self.basis
                and self.basis.observed_until <= min(now, departure_at)
                and (self.basis.valid_until > max(now, departure_at))
            ):
                duration = (
                    Decimal(str(route.distance_m)) * self.basis.duration_s / self.basis.distance_m
                ).quantize(Decimal("0.001"))
        arrival = None
        if duration is not None:
            try:
                arrival = departure_at + timedelta(seconds=float(duration))
            except (OverflowError, ValueError):
                duration, model_version = None, None
        return EtaDTO(
            segment_type=segment,
            duration_s=None if duration is None else float(duration),
            estimated_arrival_at=arrival,
            method=EtaMethod.UNAVAILABLE if duration is None else method,
            model_version=model_version,
            updated_at=now,
        )
