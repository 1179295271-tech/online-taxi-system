"""C01 admin-side contracts: qualification review, TicketDTO and rule catalog snapshots."""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from app.common.contracts import (
    ContractModel,
    Identifier,
    Money,
    NonNegativeNumber,
    SignedMoney,
    Version,
)
from app.modules.auth.schemas import Role
from app.modules.driver.schemas import (
    MaterialType,
    PlateNo,
    QualificationSubmissionDTO,
    ReviewStatus,
    VersionNo,
)
from app.modules.order.schemas import BillingStatus, OrderStatus, OrderType, PaymentStatus


class ReviewDecision(StrEnum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


class QualificationReviewCommand(ContractModel):
    """POST /admin/qualifications: review one submitted material version."""

    submission_id: Identifier
    version_no: VersionNo
    decision: ReviewDecision
    opinion: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def rejection_reason(self):
        if self.decision == ReviewDecision.REJECTED and not (self.opinion and self.opinion.strip()):
            raise ValueError("Rejecting a submission requires an opinion")
        return self


class QualificationReviewDTO(ContractModel):
    """Review result: the decided submission plus the refreshed aggregate statuses."""

    submission: QualificationSubmissionDTO
    identity_status: ReviewStatus | None = None
    driver_qualification_status: ReviewStatus | None
    vehicle_approval_status: ReviewStatus | None

    @model_validator(mode="after")
    def decided_review(self):
        if self.submission.status == ReviewStatus.PENDING:
            raise ValueError("A review decision cannot leave the submission PENDING")
        if (
            self.submission.material_type == MaterialType.VEHICLE
            and self.vehicle_approval_status is None
        ):
            raise ValueError("Reviewing vehicle material reports the vehicle approval status")
        return self


class TicketType(StrEnum):
    LOST_ITEM = "LOST_ITEM"
    REFUND = "REFUND"
    COMPLAINT = "COMPLAINT"
    NO_SHOW = "NO_SHOW"
    APPEAL = "APPEAL"
    TERMINATE = "TERMINATE"


class TicketStatus(StrEnum):
    OPEN = "OPEN"
    PROCESSING = "PROCESSING"
    RESOLVED = "RESOLVED"


class TicketEventType(StrEnum):
    CREATED = "CREATED"
    EVIDENCE = "EVIDENCE"
    COMMENT = "COMMENT"
    RESOLVED = "RESOLVED"


class TicketEventDTO(ContractModel):
    id: Identifier
    ticket_id: Identifier
    actor_id: Identifier
    event_type: TicketEventType
    content: str = Field(min_length=1, max_length=2000)
    file_id: Identifier | None
    created_at: AwareDatetime


class TicketDTO(ContractModel):
    id: Identifier
    order_id: Identifier
    ticket_type: TicketType
    status: TicketStatus
    content: str = Field(min_length=1, max_length=2000)
    evidence_file_ids: list[Identifier]
    result: str | None
    handler_id: Identifier | None
    created_at: AwareDatetime
    events: list[TicketEventDTO]

    @model_validator(mode="after")
    def ticket_consistency(self):
        if any(e.ticket_id != self.id for e in self.events):
            raise ValueError("Ticket events must belong to this ticket")
        if self.status == TicketStatus.OPEN:
            if self.result is not None or self.handler_id is not None:
                raise ValueError("Open tickets have no handler or resolution")
        elif self.handler_id is None:
            raise ValueError("Handled tickets require handler_id")
        if self.status == TicketStatus.RESOLVED:
            if not (self.result and self.result.strip()):
                raise ValueError("Resolved tickets require a result")
        elif self.result is not None:
            raise ValueError("Only resolved tickets carry a result")
        return self


class CreateTicketRequest(ContractModel):
    order_id: Identifier
    ticket_type: TicketType
    content: str = Field(min_length=1, max_length=2000)
    evidence_file_ids: list[Identifier] = Field(default_factory=list)


class AppendTicketEventRequest(ContractModel):
    event_type: TicketEventType
    content: str = Field(min_length=1, max_length=2000)
    file_id: Identifier | None = None

    @model_validator(mode="after")
    def appendable_event(self):
        if self.event_type in (TicketEventType.CREATED, TicketEventType.RESOLVED):
            raise ValueError("CREATED and RESOLVED events are written by ticket commands only")
        return self


class TicketDecision(StrEnum):
    RESOLVED = "RESOLVED"
    REJECTED = "REJECTED"


class ResolveTicketRequest(ContractModel):
    """POST /admin/tickets/{id}/resolve. Tickets have no version column, so concurrency uses
    expected_status conditional update plus the Idempotency-Key header."""

    decision: TicketDecision
    reason: str = Field(min_length=1, max_length=500)
    expected_status: TicketStatus

    @model_validator(mode="after")
    def unresolved_expected_status(self):
        if self.expected_status == TicketStatus.RESOLVED:
            raise ValueError("Resolved tickets cannot be resolved again")
        return self


class VehicleTypeDTO(ContractModel):
    id: Identifier
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=32)
    enabled: bool


class PromotionSnapshot(ContractModel):
    """Read-only promotion version facts; order locking and quota belong to D."""

    id: Identifier
    promotion_id: Identifier
    version_no: VersionNo
    min_fare: Money
    discount_amount: Money
    per_user_limit: Annotated[int, Field(ge=1, strict=True)]
    vehicle_type_id: Identifier | None
    valid_from: AwareDatetime
    valid_until: AwareDatetime

    @model_validator(mode="after")
    def window_and_amount(self):
        if self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        if Decimal(self.discount_amount) <= 0:
            raise ValueError("discount_amount must be positive")
        return self


class AccountStatus(StrEnum):
    ACTIVE = "ACTIVE"
    DISABLED = "DISABLED"


class AccountDTO(ContractModel):
    id: Identifier
    role: Role
    display_name: str
    phone_masked: str
    status: AccountStatus
    identity_status: str
    created_at: AwareDatetime


class AccountDetailDTO(AccountDTO):
    driver_id: Identifier | None
    qualification_status: ReviewStatus | None
    online: bool | None


class AccountStatusChangeRequest(ContractModel):
    status: AccountStatus
    reason: str = Field(min_length=1, max_length=500)


class AccountStatusChangeResult(ContractModel):
    account_id: Identifier
    status: AccountStatus
    audit_id: Identifier


# ---------------- C08 admin configuration: vehicles, pricing versions and promotions ----------------

CatalogCode = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=32, pattern=r"^[A-Za-z0-9][A-Za-z0-9_-]*$"),
]
DistanceKm = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9][0-9]*)\.[0-9]{3}$")]
DurationMin = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9][0-9]*)\.[0-9]{3}$")]
UnitPrice = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9][0-9]*)\.[0-9]{4}$")]

_MONEY_MAX = Decimal("99999999.99")
_SCALE3_MAX = Decimal("99999.999")
_SCALE4_MAX = Decimal("999999.9999")


class VehicleTypeCreateRequest(ContractModel):
    code: CatalogCode
    name: str = Field(min_length=1, max_length=32)


class VehicleTypeUpdateRequest(ContractModel):
    name: str | None = Field(default=None, min_length=1, max_length=32)
    enabled: bool | None = None
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def something_to_change(self):
        if self.name is None and self.enabled is None:
            raise ValueError("name or enabled is required")
        return self


class VehicleTypeChangeResult(ContractModel):
    vehicle_type: VehicleTypeDTO
    audit_id: Identifier


class AdminVehicleDTO(ContractModel):
    id: Identifier
    driver_id: Identifier
    driver_name: str
    vehicle_type_id: Identifier
    vehicle_type_code: str
    vehicle_type_name: str
    plate_no: PlateNo
    approval_status: ReviewStatus
    enabled: bool
    created_at: AwareDatetime


class VehicleRegisterRequest(ContractModel):
    """Admin registers a vehicle for a driver; it still goes through material review."""

    driver_id: Identifier
    vehicle_type_id: Identifier
    plate_no: PlateNo
    file_id: Identifier
    reason: str | None = Field(default=None, max_length=500)


class VehicleRegisterResult(ContractModel):
    vehicle: AdminVehicleDTO
    submission_id: Identifier


class VehicleUpdateRequest(ContractModel):
    plate_no: PlateNo | None = None
    vehicle_type_id: Identifier | None = None
    enabled: bool | None = None
    reason: str = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def something_to_change(self):
        if self.plate_no is None and self.vehicle_type_id is None and self.enabled is None:
            raise ValueError("plate_no, vehicle_type_id or enabled is required")
        return self


class VehicleChangeResult(ContractModel):
    vehicle: AdminVehicleDTO
    audit_id: Identifier


class PricingAmounts(ContractModel):
    """Shared fee inputs for publishing a pricing version and for trial calculation."""

    base_fare: Money
    base_distance_km: DistanceKm
    base_duration_min: DurationMin
    price_per_km: UnitPrice
    price_per_min: UnitPrice

    @model_validator(mode="after")
    def amount_limits(self):
        if Decimal(self.base_fare) > _MONEY_MAX:
            raise ValueError("base_fare exceeds the stored range")
        if Decimal(self.base_distance_km) > _SCALE3_MAX or Decimal(self.base_duration_min) > _SCALE3_MAX:
            raise ValueError("included distance or duration exceeds the stored range")
        if Decimal(self.price_per_km) > _SCALE4_MAX or Decimal(self.price_per_min) > _SCALE4_MAX:
            raise ValueError("unit price exceeds the stored range")
        return self


class PricingVersionCreateRequest(PricingAmounts):
    vehicle_type_id: Identifier
    effective_at: AwareDatetime
    expires_at: AwareDatetime | None = None
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def effective_window(self):
        if self.expires_at is not None and self.expires_at <= self.effective_at:
            raise ValueError("expires_at must be after effective_at")
        return self


class PricingVersionDTO(ContractModel):
    id: Identifier
    vehicle_type_id: Identifier
    version_no: VersionNo
    base_fare: Money
    base_distance_km: DistanceKm
    base_duration_min: DurationMin
    price_per_km: UnitPrice
    price_per_min: UnitPrice
    effective_at: AwareDatetime
    expires_at: AwareDatetime | None
    created_at: AwareDatetime


class PricingTrialRequest(PricingAmounts):
    """Admin trial before publishing: same FareService as quotes and settlement."""

    distance_m: NonNegativeNumber
    duration_s: NonNegativeNumber
    discount: Money = "0.00"


class PromotionVersionDTO(ContractModel):
    id: Identifier
    promotion_id: Identifier
    version_no: VersionNo
    min_fare: Money
    discount_amount: Money
    per_user_limit: Annotated[int, Field(ge=1, strict=True)]
    vehicle_type_id: Identifier | None
    valid_from: AwareDatetime
    valid_until: AwareDatetime


class PromotionAdminDTO(ContractModel):
    id: Identifier
    code: CatalogCode
    name: str = Field(min_length=1, max_length=64)
    total_quota: Annotated[int, Field(ge=1, strict=True)]
    reserved_count: Annotated[int, Field(ge=0, strict=True)]
    used_count: Annotated[int, Field(ge=0, strict=True)]
    remaining_quota: Annotated[int, Field(ge=0, strict=True)]
    enabled: bool
    created_at: AwareDatetime
    versions: list[PromotionVersionDTO]


class PromotionPublishRequest(ContractModel):
    """Create a promotion (promotion_id omitted) or add a version to an existing one."""

    promotion_id: Identifier | None = None
    code: CatalogCode | None = None
    name: str | None = Field(default=None, min_length=1, max_length=64)
    total_quota: Annotated[int, Field(ge=1, strict=True)] | None = None
    min_fare: Money = "0.00"
    discount_amount: Money
    per_user_limit: Annotated[int, Field(ge=1, strict=True)] = 1
    vehicle_type_id: Identifier | None = None
    valid_from: AwareDatetime
    valid_until: AwareDatetime
    enabled: bool | None = None
    reason: str | None = Field(default=None, max_length=500)

    @model_validator(mode="after")
    def publish_shape(self):
        if self.valid_until <= self.valid_from:
            raise ValueError("valid_until must be after valid_from")
        if Decimal(self.discount_amount) <= 0:
            raise ValueError("discount_amount must be positive")
        if self.promotion_id is None:
            if self.code is None or self.name is None or self.total_quota is None:
                raise ValueError("A new promotion requires code, name and total_quota")
        elif self.code is not None:
            raise ValueError("Promotion code cannot be changed; omit code when adding a version")
        return self


class CouponOffer(ContractModel):
    name: str
    discount_amount: Money
    min_fare: Money


class WalletCoupon(CouponOffer):
    promotion_version_id: Identifier
    source: Literal["DAILY", "ADMIN"]
    valid_until: AwareDatetime


class CouponCenter(ContractModel):
    offers: list[CouponOffer]
    claimed_today: bool
    coupons: list[WalletCoupon]


class AdminCouponRequest(ContractModel):
    phone: str = Field(pattern=r"^1[3-9][0-9]{9}$")
    discount_amount: Money = Field(max_length=11)
    min_fare: Money = Field(max_length=11)

    @model_validator(mode="after")
    def positive_discount(self):
        if Decimal(self.discount_amount) <= 0:
            raise ValueError("优惠金额必须大于零")
        return self


class AvailablePromotionDTO(ContractModel):
    """Read-only catalog view for passengers; D07 still re-checks and reserves quota."""

    promotion_version_id: Identifier
    promotion_id: Identifier
    code: CatalogCode
    name: str = Field(min_length=1, max_length=64)
    discount_amount: Money
    min_fare: Money
    per_user_limit: Annotated[int, Field(ge=1, strict=True)]
    remaining_uses: Annotated[int, Field(ge=1, strict=True)]
    vehicle_type_id: Identifier | None
    valid_from: AwareDatetime
    valid_until: AwareDatetime


# ---------------- C09 admin order monitoring and operation reports ----------------


class AdminOrderLogDTO(ContractModel):
    from_status: OrderStatus | None
    to_status: OrderStatus
    event: str
    actor_id: Identifier | None
    reason: str
    occurred_at: AwareDatetime


class AdminOrderDTO(ContractModel):
    """后台订单监控条目：订单摘要、异常标记与全流程状态轨迹。"""

    id: Identifier
    order_no: str
    order_type: OrderType
    status: OrderStatus
    display_status: str
    version: Version
    vehicle_type_id: Identifier
    passenger_id: Identifier
    passenger_name: str
    driver_id: Identifier | None
    driver_name: str | None
    vehicle_plate: str | None
    created_at: AwareDatetime
    appointment_at: AwareDatetime | None
    accepted_at: AwareDatetime | None
    ended_at: AwareDatetime | None
    paid_at: AwareDatetime | None
    estimated_fare: Money
    actual_fare: Money | None
    billing_status: BillingStatus
    billing_review_reason: str | None
    payment_status: PaymentStatus | None
    payment_id: Identifier | None
    open_tickets: Annotated[int, Field(ge=0, strict=True)]
    status_history: list[AdminOrderLogDTO]


class ReportStatusCount(ContractModel):
    status: OrderStatus
    count: Annotated[int, Field(ge=0, strict=True)]


class ReportOrderSummary(ContractModel):
    total: Annotated[int, Field(ge=0, strict=True)]
    immediate: Annotated[int, Field(ge=0, strict=True)]
    reservation: Annotated[int, Field(ge=0, strict=True)]
    completed: Annotated[int, Field(ge=0, strict=True)]
    cancelled: Annotated[int, Field(ge=0, strict=True)]
    abnormal_observation: Annotated[int, Field(ge=0, strict=True)]
    by_status: list[ReportStatusCount]


class ReportPaymentSummary(ContractModel):
    succeeded_count: Annotated[int, Field(ge=0, strict=True)]
    succeeded_total: Money


class ReportSettlementSummary(ContractModel):
    income_total: Money
    income_count: Annotated[int, Field(ge=0, strict=True)]
    refund_total: Money
    refund_count: Annotated[int, Field(ge=0, strict=True)]
    net_income: SignedMoney


class ReportDailyPoint(ContractModel):
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    orders_created: Annotated[int, Field(ge=0, strict=True)]
    payments_succeeded: Annotated[int, Field(ge=0, strict=True)]
    collected_total: Money


class AdminReportDTO(ContractModel):
    from_at: AwareDatetime
    to_at: AwareDatetime
    vehicle_type_id: Identifier | None
    timezone: str
    definitions: dict[str, str]
    orders: ReportOrderSummary
    payments: ReportPaymentSummary
    settlements: ReportSettlementSummary
    daily: list[ReportDailyPoint]
