"""C01 driver-side contracts: qualification materials, online switching and location upload."""

from enum import StrEnum
from typing import Annotated

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from app.common.contracts import ContractModel, Identifier, Money, SignedMoney, Version
from app.core.http import Page
from app.modules.intelligent.schemas import PlaceDTO, PointDTO
from app.modules.order.schemas import OrderStatus, PositionSource


class MaterialType(StrEnum):
    IDENTITY = "IDENTITY"
    DRIVING = "DRIVING"
    VEHICLE = "VEHICLE"


class ReviewStatus(StrEnum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


PlateNo = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=16)]
VersionNo = Annotated[int, Field(ge=1, strict=True)]


class VehicleInput(ContractModel):
    plate_no: PlateNo
    vehicle_type_id: Identifier


class SubmitMaterialsRequest(ContractModel):
    material_type: MaterialType
    file_id: Identifier
    vehicle: VehicleInput | None = None

    @model_validator(mode="after")
    def vehicle_for_vehicle_material(self):
        if (self.material_type == MaterialType.VEHICLE) != (self.vehicle is not None):
            raise ValueError("vehicle is required exactly when material_type is VEHICLE")
        return self


class QualificationSubmissionDTO(ContractModel):
    id: Identifier
    account_id: Identifier
    material_type: MaterialType
    file_id: Identifier
    vehicle_id: Identifier | None
    version_no: VersionNo
    status: ReviewStatus
    reviewer_id: Identifier | None
    reviewed_at: AwareDatetime | None
    opinion: str | None
    created_at: AwareDatetime

    @model_validator(mode="after")
    def review_consistency(self):
        if self.status == ReviewStatus.PENDING:
            if self.reviewer_id is not None or self.reviewed_at is not None or self.opinion is not None:
                raise ValueError("Pending submissions carry no reviewer, review time or opinion")
        elif self.reviewer_id is None or self.reviewed_at is None:
            raise ValueError("Reviewed submissions require reviewer and review time")
        if self.status == ReviewStatus.REJECTED and not (self.opinion and self.opinion.strip()):
            raise ValueError("Rejected submissions require a reason in opinion")
        if self.material_type == MaterialType.VEHICLE and self.vehicle_id is None:
            raise ValueError("Vehicle material must link a vehicle")
        return self


class VehicleSummaryDTO(ContractModel):
    id: Identifier
    vehicle_type_id: Identifier
    plate_no: PlateNo
    approval_status: ReviewStatus
    enabled: bool


class MaterialReviewSummary(ContractModel):
    material_type: MaterialType
    version_no: VersionNo
    status: ReviewStatus
    opinion: str | None
    reviewed_at: AwareDatetime | None

    @model_validator(mode="after")
    def review_state(self):
        if self.status == ReviewStatus.PENDING:
            if self.reviewed_at is not None or self.opinion is not None:
                raise ValueError("Pending review summary carries no review time or opinion")
        elif self.reviewed_at is None:
            raise ValueError("Reviewed summaries require reviewed_at")
        if self.status == ReviewStatus.REJECTED and not (self.opinion and self.opinion.strip()):
            raise ValueError("Rejected summaries carry the rejection reason")
        return self


class PendingOfferDTO(ContractModel):
    id: Identifier
    order_id: Identifier
    expected_version: Version
    deadline: AwareDatetime
    appointment_at: AwareDatetime | None
    origin: PlaceDTO
    destination: PlaceDTO
    estimated_fare: Money


class DriverProfileDTO(ContractModel):
    average_score: str | None = None
    simulation_average_score: str | None = None
    driver_id: Identifier
    qualification_status: ReviewStatus
    online: bool
    active_vehicle_id: Identifier | None
    vehicles: list[VehicleSummaryDTO]
    review_summary: list[MaterialReviewSummary]
    pending_offer: PendingOfferDTO | None = None

    @model_validator(mode="after")
    def profile_consistency(self):
        if self.online and self.active_vehicle_id is None:
            raise ValueError("Online driver has an active vehicle")
        if self.active_vehicle_id is not None and all(
            v.id != self.active_vehicle_id for v in self.vehicles
        ):
            raise ValueError("active_vehicle_id must be one of the driver's vehicles")
        materials = [s.material_type for s in self.review_summary]
        if len(materials) != len(set(materials)):
            raise ValueError("review_summary keeps one latest version per material type")
        return self


class OnlineRequest(ContractModel):
    online: bool
    vehicle_id: Identifier | None = None

    @model_validator(mode="after")
    def vehicle_binding(self):
        if self.online and self.vehicle_id is None:
            raise ValueError("Going online requires a vehicle_id")
        if not self.online and self.vehicle_id is not None:
            raise ValueError("Going offline does not take a vehicle_id")
        return self


class OnlineStatusDTO(ContractModel):
    driver_id: Identifier
    online: bool
    active_vehicle_id: Identifier | None
    online_at: AwareDatetime | None
    eligible_until: AwareDatetime | None

    @model_validator(mode="after")
    def shift_consistency(self):
        if self.online and (self.active_vehicle_id is None or self.online_at is None):
            raise ValueError("Online drivers require an active vehicle and online_at")
        if not self.online and any(
            value is not None for value in (self.active_vehicle_id, self.online_at, self.eligible_until)
        ):
            raise ValueError("Offline drivers carry no shift fields")
        return self


class LocationUploadRequest(PointDTO):
    collected_at: AwareDatetime
    source: PositionSource


class LocationStatus(StrEnum):
    ACCEPTED = "ACCEPTED"
    SUSPECT = "SUSPECT"


class LocationAcceptedDTO(ContractModel):
    received_at: AwareDatetime
    status: LocationStatus


class HallOrderSummary(ContractModel):
    """可抢订单摘要：待派单且车型匹配当前司机出车车辆，接单命令使用 id 与 version。"""

    id: Identifier
    order_no: str = Field(min_length=1, max_length=32)
    status: OrderStatus
    version: Version
    vehicle_type_id: Identifier
    origin: PlaceDTO
    destination: PlaceDTO
    appointment_at: AwareDatetime | None
    accept_deadline: AwareDatetime
    created_at: AwareDatetime
    paired_experience: bool = False
    estimated_fare: Money | None = None


class IncomeEntryType(StrEnum):
    INCOME = "INCOME"
    REFUND = "REFUND"


class IncomeEntryDTO(ContractModel):
    """一笔结算流水：INCOME 入账为正，REFUND 退款冲正为负（有符号金额）。"""

    id: Identifier
    order_id: Identifier
    order_no: str = Field(min_length=1, max_length=32)
    entry_type: IncomeEntryType
    amount: SignedMoney
    occurred_at: AwareDatetime


class IncomeSummaryDTO(ContractModel):
    total_income: Money
    total_refund: Money
    net_income: SignedMoney
    entry_count: Annotated[int, Field(ge=0, strict=True)]


class DriverIncomeDTO(ContractModel):
    from_at: AwareDatetime | None
    to_at: AwareDatetime | None
    summary: IncomeSummaryDTO
    entries: Page[IncomeEntryDTO]
