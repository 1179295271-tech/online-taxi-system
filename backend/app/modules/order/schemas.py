"""D01 request/response contracts. Existing OrderSummary stays wire-compatible."""

from decimal import Decimal
from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, BaseModel, Field, model_validator

from app.common.contracts import ContractModel, Identifier, Money, SignedMoney, Version
from app.core.http import Result
from app.modules.intelligent.schemas import EtaDTO, EtaMethod, PlaceDTO, PointDTO, RouteDTO, SegmentType


class OrderStatus(StrEnum):
    SCHEDULED = "SCHEDULED"
    DISPATCHING = "DISPATCHING"
    OFFERED = "OFFERED"
    ACCEPTED = "ACCEPTED"
    ARRIVED = "ARRIVED"
    IN_TRIP = "IN_TRIP"
    WAIT_PAYMENT = "WAIT_PAYMENT"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class OrderSummary(BaseModel):
    is_example: bool = False
    id: str
    order_no: str
    status: OrderStatus
    version: int
    actual_fare: str | None


class OrderType(StrEnum):
    IMMEDIATE = "IMMEDIATE"
    RESERVATION = "RESERVATION"


class BillingStatus(StrEnum):
    NOT_READY = "NOT_READY"
    OBSERVING = "OBSERVING"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    FROZEN = "FROZEN"


class PaymentStatus(StrEnum):
    CREATED = "CREATED"
    PROCESSING = "PROCESSING"
    UNKNOWN = "UNKNOWN"
    FAILED = "FAILED"
    SUCCEEDED = "SUCCEEDED"


class FareDTO(ContractModel):
    base: Money
    distance: Money
    duration: Money
    discount: Money
    rounding_adjustment: SignedMoney
    total: Money

    @model_validator(mode="after")
    def displayed_components(self):
        expected = max(
            Decimal("0.00"),
            Decimal(self.base)
            + Decimal(self.distance)
            + Decimal(self.duration)
            - Decimal(self.discount)
            + Decimal(self.rounding_adjustment),
        )
        if Decimal(self.total) != expected:
            raise ValueError("Displayed fare components must agree with the payable total")
        return self


class QuoteRequest(ContractModel):
    origin: PlaceDTO
    destination: PlaceDTO
    vehicle_type_id: Identifier
    departure_at: AwareDatetime
    promotion_version_id: Identifier | None = None


class QuoteDTO(ContractModel):
    quote_id: Identifier
    expires_at: AwareDatetime
    origin: PlaceDTO
    destination: PlaceDTO
    vehicle_type_id: Identifier
    departure_at: AwareDatetime
    pricing_rule_id: Identifier
    promotion_version_id: Identifier | None
    route: RouteDTO
    service_eta: EtaDTO
    fare: FareDTO
    simulated: bool = False
    historical_basis_version: str | None = None

    @model_validator(mode="after")
    def quote_eta(self):
        if self.service_eta.segment_type != SegmentType.SERVICE:
            raise ValueError("A quote uses the service segment only")
        if self.service_eta.method == EtaMethod.UNAVAILABLE:
            raise ValueError("A priced quote needs a usable service duration")
        return self


class CreateOrderRequest(ContractModel):
    pickup_note: str | None = Field(default=None, max_length=120)
    quote_id: Identifier
    type: OrderType
    appointment_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def reservation_time(self):
        if (self.type == OrderType.RESERVATION) != (self.appointment_at is not None):
            raise ValueError("appointment_at is required only for RESERVATION")
        return self


class OrderCommand(ContractModel):
    expected_version: Version


class StartOrderRequest(OrderCommand):
    boarding_code: str = Field(pattern=r"^[0-9]{4}$")


class CancelOrderRequest(OrderCommand):
    reason: str = Field(min_length=1, max_length=200)


class AcceptOrderRequest(OrderCommand):
    offer_id: Identifier | None = None


class RejectOfferRequest(ContractModel):
    reason: str = Field(min_length=1, max_length=200)


class CreatePaymentRequest(ContractModel):
    channel: str = Field(min_length=1, max_length=32)


class RefundRequest(ContractModel):
    ticket_id: Identifier
    payment_id: Identifier
    amount: Money
    reason: str = Field(min_length=1, max_length=200)


class RefundDTO(ContractModel):
    id: Identifier
    payment_id: Identifier
    order_id: Identifier
    ticket_id: Identifier | None
    amount: Money
    status: Literal["PENDING", "CONFIRMED", "FAILED", "UNKNOWN"]
    provider_ref: str | None
    confirmed_at: AwareDatetime | None
    created_at: AwareDatetime
    updated_at: AwareDatetime
    last_error: str | None

    @model_validator(mode="after")
    def confirmed_refund(self):
        if (self.status == "CONFIRMED") != (self.confirmed_at is not None):
            raise ValueError("Only confirmed refunds carry confirmed_at")
        if self.status == "CONFIRMED" and not self.provider_ref:
            raise ValueError("Confirmed refunds require provider_ref")
        return self


class DriverDTO(ContractModel):
    average_score: str | None = None
    id: Identifier
    display_name: str
    phone_masked: str


class VehicleDTO(ContractModel):
    id: Identifier
    vehicle_type_id: Identifier
    plate_no: str


class PositionSource(StrEnum):
    REAL = "REAL"
    SIMULATED = "SIMULATED"


class PositionDTO(PointDTO):
    source: PositionSource
    collected_at: AwareDatetime
    received_at: AwareDatetime


class OrderStatusEntry(ContractModel):
    from_status: OrderStatus | None
    to_status: OrderStatus
    event: str
    actor_id: Identifier | None
    reason: str
    occurred_at: AwareDatetime


class OrderDTO(ContractModel):
    pickup_note: str | None = None
    boarding_code: str | None = None
    scenario_id: str | None = None
    driver_simulation: bool = False
    id: Identifier
    order_no: str
    order_type: OrderType
    quote_id: Identifier
    status: OrderStatus
    display_status: str
    version: Version
    origin: PlaceDTO
    destination: PlaceDTO
    vehicle_type_id: Identifier
    pricing_rule_id: Identifier
    promotion_version_id: Identifier | None
    created_at: AwareDatetime
    appointment_at: AwareDatetime | None
    dispatch_at: AwareDatetime
    accept_deadline: AwareDatetime
    accepted_at: AwareDatetime | None
    arrived_at: AwareDatetime | None
    started_at: AwareDatetime | None
    ended_at: AwareDatetime | None
    paid_at: AwareDatetime | None
    estimated_end_at: AwareDatetime
    driver: DriverDTO | None
    vehicle: VehicleDTO | None
    pickup_route: RouteDTO | None
    service_route: RouteDTO
    pickup_eta: EtaDTO | None
    service_eta: EtaDTO
    position: PositionDTO | None
    position_source: PositionSource | None
    position_updated_at: AwareDatetime | None
    estimated_fare: Money
    estimated_fare_detail: FareDTO
    actual_fare: Money | None
    fare_detail: FareDTO | None
    fare_difference: SignedMoney | None
    actual_distance_m: float | None = Field(ge=0, allow_inf_nan=False, strict=True)
    actual_duration_s: float | None = Field(ge=0, allow_inf_nan=False, strict=True)
    payment_status: PaymentStatus | None
    review_status: Literal["NOT_AVAILABLE", "AVAILABLE", "SUBMITTED"]
    cancel_reason: str | None
    simulated: bool = False
    historical_basis_version: str | None = None
    status_history: list[OrderStatusEntry] = Field(default_factory=list)
    billing_status: BillingStatus = BillingStatus.NOT_READY
    billing_review_reason: str | None = None
    observation_source: PositionSource | None = None

    @model_validator(mode="after")
    def segmented_and_financial_fields(self):
        if self.service_eta.segment_type != SegmentType.SERVICE:
            raise ValueError("service_eta must describe SERVICE")
        if self.pickup_eta and self.pickup_eta.segment_type != SegmentType.PICKUP:
            raise ValueError("pickup_eta must describe PICKUP")
        if self.estimated_fare != self.estimated_fare_detail.total:
            raise ValueError("Estimated total differs from fare detail")
        if (self.actual_fare is None) != (self.fare_detail is None):
            raise ValueError("Actual total and its detail must be available together")
        if self.fare_detail and self.actual_fare != self.fare_detail.total:
            raise ValueError("Actual total differs from fare detail")
        if self.actual_fare is None:
            if self.fare_difference is not None:
                raise ValueError("Unknown actual fare has no fare difference")
        elif self.fare_difference is None or Decimal(self.fare_difference) != (
            Decimal(self.actual_fare) - Decimal(self.estimated_fare)
        ):
            raise ValueError("Fare difference must be actual minus estimate")
        if (self.order_type == OrderType.RESERVATION) != (self.appointment_at is not None):
            raise ValueError("Reservation orders require an appointment time")
        if self.position is None:
            if self.position_source is not None or self.position_updated_at is not None:
                raise ValueError("Unknown position has no source or timestamp")
        elif (
            self.position_source != self.position.source
            or self.position_updated_at != self.position.collected_at
        ):
            raise ValueError("Position metadata must agree with the observation")
        bound = {
            OrderStatus.ACCEPTED,
            OrderStatus.ARRIVED,
            OrderStatus.IN_TRIP,
            OrderStatus.WAIT_PAYMENT,
            OrderStatus.COMPLETED,
        }
        if self.status in bound and (
            self.driver is None or self.vehicle is None or self.accepted_at is None
        ):
            raise ValueError("Accepted trips require a driver, vehicle and accepted time")
        if self.status in {OrderStatus.WAIT_PAYMENT, OrderStatus.COMPLETED} and any(
            value is None
            for value in (
                self.started_at,
                self.ended_at,
                self.actual_distance_m,
                self.actual_duration_s,
                self.actual_fare,
            )
        ):
            raise ValueError("A frozen bill requires actual service observations")
        if self.started_at and self.ended_at and self.ended_at < self.started_at:
            raise ValueError("Service cannot end before it starts")
        if self.status == OrderStatus.COMPLETED and (
            self.payment_status != PaymentStatus.SUCCEEDED
            or self.paid_at is None
            or self.actual_fare is None
        ):
            raise ValueError("Completed orders require confirmed payment and an actual bill")
        return self


class PaymentDTO(ContractModel):
    id: Identifier
    order_id: Identifier
    provider: str = Field(min_length=1, max_length=32)
    status: PaymentStatus
    amount: Money
    provider_trade_no: str | None
    payment_parameters: dict[str, str] | None
    confirmed_at: AwareDatetime | None
    updated_at: AwareDatetime

    @model_validator(mode="after")
    def confirmed_payment(self):
        if self.status == PaymentStatus.SUCCEEDED and self.confirmed_at is None:
            raise ValueError("Successful payments require a confirmation time")
        if self.status != PaymentStatus.SUCCEEDED and self.confirmed_at is not None:
            raise ValueError("Only successful payments are confirmed")
        return self


class StateConflictDetails(ContractModel):
    order_id: Identifier
    status: OrderStatus
    version: Version


class QuoteChangedDetails(ContractModel):
    quote_id: Identifier
    reason: Literal["EXPIRED", "RULE_CHANGED", "PROMOTION_CHANGED"]
    replacement_quote: QuoteDTO | None


class StateConflictError(ContractModel):
    code: Literal["STATE_CONFLICT"]
    message: str
    details: StateConflictDetails
    trace_id: str


class QuoteChangedError(ContractModel):
    code: Literal["QUOTE_CHANGED"]
    message: str
    details: QuoteChangedDetails
    trace_id: str


class StateConflictResponse(ContractModel):
    error: StateConflictError


class QuoteChangedResponse(ContractModel):
    error: QuoteChangedError


class QuoteResponse(Result[QuoteDTO]):
    pass


class OrderResponse(Result[OrderDTO]):
    pass


class PaymentResponse(Result[PaymentDTO]):
    pass
