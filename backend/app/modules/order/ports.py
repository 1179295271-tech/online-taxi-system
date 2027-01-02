"""D01 structural service interfaces, shared with A01/C01. No implementations."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Literal, Protocol

from pydantic import AwareDatetime, Field, model_validator
from sqlalchemy.orm import Session

from app.common.contracts import ContractModel, Identifier, Money, NonNegativeNumber
from app.modules.auth.schemas import Role
from app.modules.intelligent.schemas import EtaDTO, PlaceDTO, RouteDTO, SegmentType

from .schemas import (
    AcceptOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    CreatePaymentRequest,
    FareDTO,
    OrderCommand,
    OrderDTO,
    PaymentDTO,
    PaymentStatus,
    PositionDTO,
    QuoteDTO,
    QuoteRequest,
    StartOrderRequest,
)

if TYPE_CHECKING:
    from .observation import ObservationReceipt, ObservationTotals


class Actor(ContractModel):
    account_id: Identifier
    role: Role


class IdentitySnapshot(ContractModel):
    account_id: Identifier
    role: Role
    identity_status: str
    active: bool


class EligibilityRequest(ContractModel):
    driver_id: Identifier
    vehicle_type_id: Identifier
    interval_start: AwareDatetime
    interval_end: AwareDatetime

    @model_validator(mode="after")
    def valid_interval(self):
        if self.interval_end < self.interval_start:
            raise ValueError("Eligibility interval ends before it starts")
        return self


class DriverEligibility(ContractModel):
    driver_id: Identifier
    vehicle_id: Identifier | None
    eligible: bool
    reason_codes: list[str]

    @model_validator(mode="after")
    def eligibility_basis(self):
        if self.eligible and (self.vehicle_id is None or self.reason_codes):
            raise ValueError("Eligible driver needs a vehicle and no rejection reasons")
        if not self.eligible and not self.reason_codes:
            raise ValueError("An ineligible driver needs a reason")
        return self


class PricingSnapshot(ContractModel):
    id: Identifier
    vehicle_type_id: Identifier
    version_no: int = Field(ge=1, strict=True)
    base_fare: Decimal = Field(ge=0, allow_inf_nan=False)
    base_distance_km: Decimal = Field(ge=0, allow_inf_nan=False)
    base_duration_min: Decimal = Field(ge=0, allow_inf_nan=False)
    price_per_km: Decimal = Field(ge=0, allow_inf_nan=False)
    price_per_min: Decimal = Field(ge=0, allow_inf_nan=False)


class TrustedPaymentResult(ContractModel):
    """Only returned by the provider adapter after verification, never browser input."""

    provider: str
    provider_trade_no: str | None
    order_no: str
    request_key: str
    amount: Money
    status: PaymentStatus
    occurred_at: AwareDatetime


class TripTotals(ContractModel):
    order_id: Identifier
    actual_distance_m: NonNegativeNumber
    actual_duration_s: NonNegativeNumber
    quality: Literal["VALID", "SUSPECT"]


class IdentityPort(Protocol):
    def require_active(self, db: Session, actor: Actor) -> IdentitySnapshot: ...
    def require_identity(self, db: Session, actor: Actor) -> IdentitySnapshot: ...


class DriverEligibilityPort(Protocol):
    def inspect(self, db: Session, request: EligibilityRequest) -> DriverEligibility: ...
    def validate_locked(self, db: Session, request: EligibilityRequest) -> DriverEligibility: ...


class RuleCatalogPort(Protocol):
    def pricing_at(
        self, db: Session, vehicle_type_id: str, departure_at: datetime
    ) -> PricingSnapshot: ...
    def pricing_version(self, db: Session, pricing_rule_id: str) -> PricingSnapshot: ...


class LocationPort(Protocol):
    def latest(self, db: Session, driver_id: str) -> PositionDTO | None: ...


class PaymentInitiation(ContractModel):
    result: TrustedPaymentResult
    payment_parameters: dict[str, str] | None


class RefundStatus(StrEnum):
    PENDING = "PENDING"
    CONFIRMED = "CONFIRMED"
    FAILED = "FAILED"
    UNKNOWN = "UNKNOWN"


class TrustedRefundResult(ContractModel):
    provider: str
    request_key: str
    original_trade_no: str
    provider_ref: str | None
    amount: Money
    status: RefundStatus
    occurred_at: AwareDatetime


class PaymentPort(Protocol):
    def initiate(
        self, order_no: str, amount: str, request_key: str, channel: str
    ) -> PaymentInitiation: ...
    def query(self, request_key: str, provider_trade_no: str | None) -> TrustedPaymentResult: ...
    def verify_notification(self, body: bytes, headers: dict[str, str]) -> TrustedPaymentResult: ...
    def refund(self, provider_trade_no: str, amount: str, request_key: str) -> TrustedRefundResult: ...
    def query_refund(self, request_key: str) -> TrustedRefundResult: ...


class RoutePort(Protocol):
    def match_node(self, network_version: str, place: PlaceDTO) -> PlaceDTO: ...
    def shortest_path(self, network_version: str, from_node_id: str, to_node_id: str) -> RouteDTO: ...


class EtaPort(Protocol):
    def predict(self, route: RouteDTO, departure_at: datetime, segment: SegmentType) -> EtaDTO: ...


class FarePort(Protocol):
    def calculate(
        self, rule: PricingSnapshot, distance_m: Decimal, duration_s: Decimal, discount: Decimal
    ) -> FareDTO: ...


class OrderPort(Protocol):
    """Outer application commands own the transaction and call lower-level ports."""

    def get(self, db: Session, actor: Actor, order_id: str) -> OrderDTO: ...
    def quote(self, actor: Actor, request: QuoteRequest) -> QuoteDTO: ...
    def create(self, actor: Actor, request: CreateOrderRequest, key: str) -> OrderDTO: ...
    def cancel(self, actor: Actor, order_id: str, command: CancelOrderRequest, key: str) -> OrderDTO: ...
    def accept(self, actor: Actor, order_id: str, command: AcceptOrderRequest, key: str) -> OrderDTO: ...
    def arrive(self, actor: Actor, order_id: str, command: OrderCommand, key: str) -> OrderDTO: ...
    def start(self, actor: Actor, order_id: str, command: StartOrderRequest, key: str) -> OrderDTO: ...
    def end(self, actor: Actor, order_id: str, command: OrderCommand, key: str) -> OrderDTO: ...


class TripObservationPort(Protocol):
    """C05 locks account/driver/vehicle/order and commits with location. Server assigns seq_no.

    PositionDTO.received_at comes from the server, not LocationUploadRequest.
    A simulator's cumulative distance is private trusted input, never an HTTP field.
    """

    def record(
        self,
        db: Session,
        order_id: str,
        driver_id: str,
        seq_no: int,
        position: PositionDTO,
        *,
        trusted_cumulative_m: Decimal | None = None,
    ) -> "ObservationReceipt": ...

    def finalize(self, db: Session, order_id: str, ended_at: datetime) -> "ObservationTotals": ...


class PaymentServicePort(Protocol):
    def initiate(
        self, actor: Actor, order_id: str, request: CreatePaymentRequest, key: str
    ) -> PaymentDTO: ...
    def confirm(self, db: Session, result: TrustedPaymentResult) -> PaymentDTO: ...
