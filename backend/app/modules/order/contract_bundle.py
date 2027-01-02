"""Explicit D01 schemas for consumer fixtures, separate from implemented HTTP APIs."""

from app.modules.intelligent.dataset import TrajectorySample
from app.modules.intelligent.schemas import DispatchResult, EtaDTO, PlaceDTO, RouteDTO

from .fixture_models import IdempotencyConflictResponse
from .ports import (
    Actor,
    DriverEligibility,
    EligibilityRequest,
    IdentitySnapshot,
    PaymentInitiation,
    PricingSnapshot,
    TripTotals,
    TrustedPaymentResult,
    TrustedRefundResult,
)
from .schemas import (
    AcceptOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    CreatePaymentRequest,
    FareDTO,
    OrderCommand,
    OrderDTO,
    OrderResponse,
    PaymentDTO,
    PaymentResponse,
    QuoteChangedResponse,
    QuoteDTO,
    QuoteRequest,
    QuoteResponse,
    RefundDTO,
    RefundRequest,
    RejectOfferRequest,
    StartOrderRequest,
    StateConflictResponse,
)

CONTRACTS = {
    cls.__name__: cls
    for cls in (
        PlaceDTO,
        RouteDTO,
        EtaDTO,
        FareDTO,
        QuoteRequest,
        QuoteDTO,
        QuoteResponse,
        CreateOrderRequest,
        OrderCommand,
        StartOrderRequest,
        AcceptOrderRequest,
        CancelOrderRequest,
        RejectOfferRequest,
        CreatePaymentRequest,
        RefundRequest,
        RefundDTO,
        OrderDTO,
        OrderResponse,
        PaymentDTO,
        PaymentResponse,
        StateConflictResponse,
        QuoteChangedResponse,
        DispatchResult,
        TrajectorySample,
        Actor,
        DriverEligibility,
        EligibilityRequest,
        IdentitySnapshot,
        PricingSnapshot,
        TrustedPaymentResult,
        TripTotals,
        PaymentInitiation,
        TrustedRefundResult,
        IdempotencyConflictResponse,
    )
}
