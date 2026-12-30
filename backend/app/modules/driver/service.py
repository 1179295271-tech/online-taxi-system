"""C03 driver profile summary, material submissions and eligibility lookup."""

from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.http import BusinessError, Page
from app.modules.admin.models import VehicleType
from app.modules.auth import files as auth_files
from app.modules.auth.service import Principal
from app.modules.driver.models import DriverProfile, QualificationSubmission, Vehicle
from app.modules.driver.ports import EligibilityReason
from app.modules.driver.schemas import (
    DriverProfileDTO,
    MaterialReviewSummary,
    MaterialType,
    QualificationSubmissionDTO,
    ReviewStatus,
    SubmitMaterialsRequest,
    VehicleSummaryDTO,
)
from app.modules.order.ports import DriverEligibility, EligibilityRequest


def aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def submission_dto(row: QualificationSubmission) -> QualificationSubmissionDTO:
    """Pending submissions hide reviewer fields (claimed handler is not a conclusion)."""
    pending = row.status == ReviewStatus.PENDING.value
    return QualificationSubmissionDTO(
        id=str(row.id),
        account_id=str(row.account_id),
        material_type=row.material_type,
        file_id=str(row.file_id),
        vehicle_id=str(row.vehicle_id) if row.vehicle_id is not None else None,
        version_no=row.version_no,
        status=row.status,
        reviewer_id=None if pending or row.reviewer_id is None else str(row.reviewer_id),
        reviewed_at=None if pending else aware(row.reviewed_at),
        opinion=None if pending else row.opinion,
        created_at=aware(row.created_at),
    )


def _profile(db: Session, account) -> DriverProfile:
    profile = db.scalar(select(DriverProfile).filter_by(account_id=account.id))
    if profile is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "暂无司机档案")
    return profile


def _vehicle_type(db: Session, vehicle_type_id: str) -> VehicleType:
    kind = db.get(VehicleType, int(vehicle_type_id))
    if kind is None or not kind.enabled:
        raise BusinessError(422, "INVALID_ARGUMENT", "车型不存在或已停用")
    return kind


def build_profile(db: Session, principal: Principal) -> DriverProfileDTO:
    account = principal.account
    profile = _profile(db, account)
    vehicles = db.scalars(select(Vehicle).filter_by(driver_id=profile.id).order_by(Vehicle.id)).all()
    latest = db.scalar(
        select(QualificationSubmission)
        .filter_by(account_id=account.id, material_type=MaterialType.IDENTITY.value)
        .order_by(QualificationSubmission.version_no.desc(), QualificationSubmission.id.desc())
        .limit(1)
    )
    summary = []
    if latest is not None:
        pending = latest.status == ReviewStatus.PENDING.value
        summary.append(
            MaterialReviewSummary(
                material_type=MaterialType.IDENTITY,
                version_no=latest.version_no,
                status=latest.status,
                opinion=None if pending else latest.opinion,
                reviewed_at=None if pending else aware(latest.reviewed_at),
            )
        )
    return DriverProfileDTO(
        driver_id=str(profile.id),
        qualification_status=profile.qualification_status,
        online=profile.online,
        active_vehicle_id=(
            str(profile.active_vehicle_id) if profile.active_vehicle_id is not None else None
        ),
        vehicles=[
            VehicleSummaryDTO(
                id=str(vehicle.id),
                vehicle_type_id=str(vehicle.vehicle_type_id),
                plate_no=vehicle.plate_no,
                approval_status=vehicle.approval_status,
                enabled=vehicle.enabled,
            )
            for vehicle in vehicles
        ],
        review_summary=summary,
    )


def submit_materials(
    db: Session, principal: Principal, body: SubmitMaterialsRequest
) -> QualificationSubmissionDTO:
    """Driver submits driving-licence or vehicle material; identity uses POST /me/identity."""
    account = principal.account
    profile = _profile(db, account)
    if body.material_type == MaterialType.IDENTITY:
        raise BusinessError(422, "INVALID_ARGUMENT", "实名材料请通过 /me/identity 提交")
    auth_files.get_owned(db, principal, body.file_id, body.material_type.value)
    vehicle_id = None
    if body.material_type == MaterialType.VEHICLE:
        kind = _vehicle_type(db, body.vehicle.vehicle_type_id)
        vehicle = db.scalar(select(Vehicle).filter_by(plate_no=body.vehicle.plate_no))
        if vehicle is None:
            vehicle = Vehicle(
                driver_id=profile.id,
                vehicle_type_id=kind.id,
                plate_no=body.vehicle.plate_no,
                approval_status=ReviewStatus.PENDING.value,
                enabled=True,
            )
            db.add(vehicle)
            db.flush()
        elif vehicle.driver_id != profile.id:
            raise BusinessError(409, "PLATE_IN_USE", "该车牌已被其他车辆登记")
        vehicle_id = vehicle.id
    next_no = (
        db.scalar(
            select(func.max(QualificationSubmission.version_no)).filter_by(
                account_id=account.id, material_type=body.material_type.value
            )
        )
        or 0
    ) + 1
    row = QualificationSubmission(
        account_id=account.id,
        vehicle_id=vehicle_id,
        material_type=body.material_type.value,
        file_id=int(body.file_id),
        version_no=next_no,
        status=ReviewStatus.PENDING.value,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return submission_dto(row)


def list_materials(
    db: Session,
    principal: Principal,
    *,
    material_type: MaterialType | None = None,
    status: ReviewStatus | None = None,
    page: int = 1,
    page_size: int = 20,
) -> Page[QualificationSubmissionDTO]:
    stmt = select(QualificationSubmission).where(
        QualificationSubmission.account_id == principal.account.id
    )
    if material_type is not None:
        stmt = stmt.where(QualificationSubmission.material_type == material_type.value)
    if status is not None:
        stmt = stmt.where(QualificationSubmission.status == status.value)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(QualificationSubmission.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page[QualificationSubmissionDTO](
        items=[submission_dto(row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


class DriverEligibilityService:
    """C01 driver.ports.DriverEligibilityService: read-only inspection for D03/D04/D09.

    The caller owns the transaction and the lock order; validate_locked assumes the caller
    already holds the driver/vehicle/order locks. Reservation-window conflicts and 15-second
    location freshness are checked by D09/C05 callers (see docs)."""

    def inspect(self, db: Session, request: EligibilityRequest) -> DriverEligibility:
        profile = db.get(DriverProfile, int(request.driver_id))
        reasons: list[str] = []
        vehicle_id = None
        if profile is None:
            reasons.append(EligibilityReason.QUALIFICATION_INVALID.value)
        else:
            if profile.qualification_status != ReviewStatus.APPROVED.value:
                reasons.append(EligibilityReason.QUALIFICATION_INVALID.value)
            if not profile.online:
                reasons.append(EligibilityReason.DRIVER_OFFLINE.value)
            if profile.busy_order_id is not None:
                reasons.append(EligibilityReason.DRIVER_BUSY.value)
            if profile.pending_offer_id is not None:
                reasons.append(EligibilityReason.PENDING_OFFER.value)
            vehicle = (
                db.get(Vehicle, profile.active_vehicle_id)
                if profile.active_vehicle_id is not None
                else None
            )
            if (
                vehicle is None
                or not vehicle.enabled
                or vehicle.approval_status != ReviewStatus.APPROVED.value
                or str(vehicle.vehicle_type_id) != request.vehicle_type_id
            ):
                reasons.append(EligibilityReason.VEHICLE_UNAVAILABLE.value)
            else:
                vehicle_id = str(vehicle.id)
        return DriverEligibility(
            driver_id=request.driver_id,
            vehicle_id=vehicle_id,
            eligible=not reasons,
            reason_codes=reasons,
        )

    def validate_locked(self, db: Session, request: EligibilityRequest) -> DriverEligibility:
        return self.inspect(db, request)


driver_eligibility = DriverEligibilityService()
