"""C01 provider contracts consumed by D01: eligibility and latest-location services."""

from enum import StrEnum
from typing import Protocol

from sqlalchemy.orm import Session

from app.modules.order.ports import DriverEligibility, EligibilityRequest
from app.modules.order.schemas import PositionDTO


class EligibilityReason(StrEnum):
    """Reason codes for DriverEligibility.reason_codes; order is not significant."""

    QUALIFICATION_INVALID = "QUALIFICATION_INVALID"
    VEHICLE_UNAVAILABLE = "VEHICLE_UNAVAILABLE"
    DRIVER_OFFLINE = "DRIVER_OFFLINE"
    DRIVER_BUSY = "DRIVER_BUSY"
    PENDING_OFFER = "PENDING_OFFER"
    RESERVATION_CONFLICT = "RESERVATION_CONFLICT"
    LOCATION_STALE = "LOCATION_STALE"


class DriverEligibilityService(Protocol):
    """Implements order.ports.DriverEligibilityPort. D owns the surrounding transaction and
    all writes to busy_order_id / pending_offer_id; C's service only inspects state."""

    def inspect(self, db: Session, request: EligibilityRequest) -> DriverEligibility: ...
    def validate_locked(self, db: Session, request: EligibilityRequest) -> DriverEligibility: ...


class LocationService(Protocol):
    """Implements order.ports.LocationPort. Locations older than 15 seconds are stale and
    must not be used as valid dispatch positions by callers."""

    def latest(self, db: Session, driver_id: str) -> PositionDTO | None: ...
