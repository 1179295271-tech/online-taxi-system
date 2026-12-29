"""C01 admin-side contracts: qualification review, TicketDTO and rule catalog snapshots."""

from decimal import Decimal
from enum import StrEnum
from typing import Annotated

from pydantic import AwareDatetime, Field, model_validator

from app.common.contracts import ContractModel, Identifier, Money
from app.modules.auth.schemas import Role
from app.modules.driver.schemas import (
    MaterialType,
    QualificationSubmissionDTO,
    ReviewStatus,
    VersionNo,
)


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
