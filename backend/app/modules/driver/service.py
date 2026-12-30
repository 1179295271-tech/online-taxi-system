"""C03 driver profile summary, material submissions and eligibility lookup."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.http import BusinessError, Page
from app.modules.admin.models import VehicleType
from app.modules.auth import files as auth_files
from app.modules.auth.models import UserAccount
from app.modules.auth.service import Principal, utcnow
from app.modules.driver.models import (
    DriverLocation,
    DriverProfile,
    DriverShift,
    QualificationSubmission,
    Vehicle,
)
from app.modules.driver.ports import EligibilityReason
from app.modules.driver.schemas import (
    DriverProfileDTO,
    HallOrderSummary,
    MaterialReviewSummary,
    MaterialType,
    OnlineRequest,
    OnlineStatusDTO,
    QualificationSubmissionDTO,
    ReviewStatus,
    SubmitMaterialsRequest,
    VehicleSummaryDTO,
)
from app.modules.intelligent.models import RouteQuote
from app.modules.order.models import RideOrder
from app.modules.order.ports import DriverEligibility, EligibilityRequest
from app.modules.order.schemas import OrderStatus, PositionDTO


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

# ---------------- C04 online switching, hall and latest location ----------------

LOCATION_FRESH = timedelta(seconds=15)


def _open_shift(db: Session, driver_id: int) -> DriverShift | None:
    return db.scalar(
        select(DriverShift)
        .where(DriverShift.driver_id == driver_id, DriverShift.offline_at.is_(None))
        .order_by(DriverShift.id.desc())
        .limit(1)
    )


def _close_open_shifts(db: Session, driver_id: int, now: datetime) -> None:
    db.execute(
        update(DriverShift)
        .where(DriverShift.driver_id == driver_id, DriverShift.offline_at.is_(None))
        .values(offline_at=now)
    )


def _ineligible(message: str, *reasons: EligibilityReason) -> BusinessError:
    return BusinessError(
        409,
        "DRIVER_INELIGIBLE",
        message,
        {"reason_codes": [reason.value for reason in reasons]},
    )


def set_online(db: Session, principal: Principal, body: OnlineRequest) -> OnlineStatusDTO:
    """出车/收车：校验资质与当班车辆，班次写入 driver_shift；同状态重放返回当前结果。"""
    profile = db.scalar(
        select(DriverProfile).filter_by(account_id=principal.account.id).with_for_update()
    )
    if profile is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "暂无司机档案")
    now = utcnow()
    if body.online:
        if profile.qualification_status != ReviewStatus.APPROVED.value:
            raise _ineligible("资质未审核通过，暂不能出车", EligibilityReason.QUALIFICATION_INVALID)
        if profile.busy_order_id is not None:
            raise BusinessError(409, "DRIVER_BUSY", "有进行中的订单，暂不能切换出车状态")
        vehicle = db.get(Vehicle, int(body.vehicle_id))
        if vehicle is None or vehicle.driver_id != profile.id:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "车辆不存在")
        kind = db.get(VehicleType, vehicle.vehicle_type_id)
        if (
            not vehicle.enabled
            or vehicle.approval_status != ReviewStatus.APPROVED.value
            or kind is None
            or not kind.enabled
        ):
            raise _ineligible("车辆未通过审核或已停用", EligibilityReason.VEHICLE_UNAVAILABLE)
        if profile.online and profile.active_vehicle_id == vehicle.id:
            shift = _open_shift(db, profile.id)
            return OnlineStatusDTO(
                driver_id=str(profile.id),
                online=True,
                active_vehicle_id=str(vehicle.id),
                online_at=aware(shift.online_at) if shift is not None else aware(now),
                eligible_until=aware(shift.eligible_until) if shift is not None else None,
            )
        _close_open_shifts(db, profile.id, now)
        profile.online = True
        profile.active_vehicle_id = vehicle.id
        profile.version += 1
        db.add(DriverShift(driver_id=profile.id, vehicle_id=vehicle.id, online_at=now))
        db.commit()
        return OnlineStatusDTO(
            driver_id=str(profile.id),
            online=True,
            active_vehicle_id=str(vehicle.id),
            online_at=aware(now),
            eligible_until=None,
        )
    if profile.busy_order_id is not None:
        raise BusinessError(409, "DRIVER_BUSY", "有进行中的订单，暂不能收车")
    if not profile.online:
        return OnlineStatusDTO(
            driver_id=str(profile.id),
            online=False,
            active_vehicle_id=None,
            online_at=None,
            eligible_until=None,
        )
    _close_open_shifts(db, profile.id, now)
    profile.online = False
    profile.active_vehicle_id = None
    profile.version += 1
    db.commit()
    return OnlineStatusDTO(
        driver_id=str(profile.id),
        online=False,
        active_vehicle_id=None,
        online_at=None,
        eligible_until=None,
    )


def location_fresh(row: DriverLocation | None, now: datetime) -> bool:
    return row is not None and row.received_at > now - LOCATION_FRESH


class DriverLocationService:
    """C01 driver.ports.LocationService: 最新位置；缺失或超过15秒未更新时返回 None。"""

    def latest(self, db: Session, driver_id: str) -> PositionDTO | None:
        text = str(driver_id)
        row = db.get(DriverLocation, int(text)) if text.isdigit() else None
        if not location_fresh(row, utcnow()):
            return None
        return PositionDTO(
            longitude=float(row.longitude),
            latitude=float(row.latitude),
            coord_system=row.coord_system,
            source=row.source,
            collected_at=aware(row.collected_at),
            received_at=aware(row.received_at),
        )


driver_locations = DriverLocationService()


def hall(
    db: Session, principal: Principal, *, page: int = 1, page_size: int = 20
) -> Page[HallOrderSummary]:
    """接单大厅：只列当前司机车型可抢的待派单；资格与位置过滤同接单复核规则。"""
    profile = _profile(db, principal.account)
    reasons: list[EligibilityReason] = []
    if profile.qualification_status != ReviewStatus.APPROVED.value:
        reasons.append(EligibilityReason.QUALIFICATION_INVALID)
    if not profile.online or profile.active_vehicle_id is None:
        reasons.append(EligibilityReason.DRIVER_OFFLINE)
    vehicle = (
        db.get(Vehicle, profile.active_vehicle_id) if profile.active_vehicle_id is not None else None
    )
    kind = db.get(VehicleType, vehicle.vehicle_type_id) if vehicle is not None else None
    if (
        vehicle is None
        or not vehicle.enabled
        or vehicle.approval_status != ReviewStatus.APPROVED.value
        or kind is None
        or not kind.enabled
    ):
        reasons.append(EligibilityReason.VEHICLE_UNAVAILABLE)
    if profile.busy_order_id is not None:
        reasons.append(EligibilityReason.DRIVER_BUSY)
    if reasons:
        raise BusinessError(
            409,
            "DRIVER_INELIGIBLE",
            "当前不满足听单条件",
            {"reason_codes": [reason.value for reason in reasons]},
        )
    now = utcnow()
    if not location_fresh(db.get(DriverLocation, profile.id), now):
        raise BusinessError(
            409,
            "LOCATION_STALE",
            "司机位置未更新或已过期，请先上报位置",
            {"reason_codes": [EligibilityReason.LOCATION_STALE.value]},
        )
    query = (
        select(RideOrder)
        .join(UserAccount, UserAccount.id == RideOrder.passenger_id)
        .where(
            RideOrder.status == OrderStatus.DISPATCHING.value,
            RideOrder.vehicle_type_id == vehicle.vehicle_type_id,
            RideOrder.accept_deadline > now,
            UserAccount.status == "ACTIVE",
        )
    )
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.scalars(
        query.order_by(RideOrder.accept_deadline, RideOrder.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    items = []
    for row in rows:
        quote = db.get(RouteQuote, row.quote_id)
        snapshot = quote.locations_json
        items.append(
            HallOrderSummary(
                id=str(row.id),
                order_no=row.order_no,
                status=row.status,
                version=row.version,
                vehicle_type_id=str(row.vehicle_type_id),
                origin=snapshot["origin"],
                destination=snapshot["destination"],
                appointment_at=aware(row.appointment_at),
                accept_deadline=aware(row.accept_deadline),
                created_at=aware(row.created_at),
                estimated_fare=quote.fare_json["total"],
            )
        )
    return Page[HallOrderSummary](items=items, page=page, page_size=page_size, total=total)
