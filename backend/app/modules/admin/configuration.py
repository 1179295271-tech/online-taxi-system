"""C08 platform configuration: vehicle types, vehicles, pricing versions and promotions.

Publishers only append immutable versions; prices already locked by quotes/orders never
change. Quota accounting (reserved/used counts and per-user limits) is executed by D07;
this module publishes the version facts and shows the current counts to admins.
"""

from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.http import BusinessError, Page
from app.modules.admin.models import (
    AuditEvent,
    CouponIssue,
    PricingRuleVersion,
    Promotion,
    PromotionVersion,
    VehicleType,
)
from app.modules.admin.schemas import (
    AdminVehicleDTO,
    AvailablePromotionDTO,
    PricingTrialRequest,
    PricingVersionCreateRequest,
    PricingVersionDTO,
    PromotionAdminDTO,
    PromotionPublishRequest,
    PromotionVersionDTO,
    VehicleChangeResult,
    VehicleRegisterRequest,
    VehicleRegisterResult,
    VehicleTypeChangeResult,
    VehicleTypeCreateRequest,
    VehicleTypeDTO,
    VehicleTypeUpdateRequest,
    VehicleUpdateRequest,
)
from app.modules.admin.service import _as_utc_naive, _to_pk
from app.modules.auth import files as auth_files
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverProfile, QualificationSubmission, Vehicle
from app.modules.driver.schemas import MaterialType, ReviewStatus
from app.modules.order.fare import FareService
from app.modules.order.models import PromotionQuota, RideOrder
from app.modules.order.ports import PricingSnapshot
from app.modules.order.schemas import FareDTO, OrderStatus

ACTIVE_ORDER_STATUSES = (
    OrderStatus.ACCEPTED.value,
    OrderStatus.ARRIVED.value,
    OrderStatus.IN_TRIP.value,
)


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _overlap(
    start: datetime, end: datetime | None, other_start: datetime, other_end: datetime | None
) -> bool:
    return (end is None or other_start < end) and (other_end is None or start < other_end)


def _enabled_vehicle_type(db: Session, vehicle_type_id: str) -> VehicleType:
    pk = _to_pk(vehicle_type_id)
    kind = db.get(VehicleType, pk) if pk is not None else None
    if kind is None or not kind.enabled:
        raise BusinessError(422, "VEHICLE_TYPE_UNAVAILABLE", "车型不存在或已停用")
    return kind


def _empty_page(model, page: int, page_size: int) -> Page:
    return Page[model](items=[], page=page, page_size=page_size, total=0)


# ---------------- vehicle types ----------------


def _vehicle_type_dto(row: VehicleType) -> VehicleTypeDTO:
    return VehicleTypeDTO(id=str(row.id), code=row.code, name=row.name, enabled=row.enabled)


def list_vehicle_types_admin(
    db: Session, *, enabled: bool | None = None, page: int = 1, page_size: int = 20
) -> Page[VehicleTypeDTO]:
    stmt = select(VehicleType)
    if enabled is not None:
        stmt = stmt.where(VehicleType.enabled == enabled)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(VehicleType.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page[VehicleTypeDTO](
        items=[_vehicle_type_dto(row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


def create_vehicle_type(
    db: Session, admin: UserAccount, body: VehicleTypeCreateRequest, trace_id: str
) -> VehicleTypeDTO:
    if db.scalar(select(VehicleType.id).filter_by(code=body.code)) is not None:
        raise BusinessError(409, "CODE_CONFLICT", "车型代码已存在", {"code": body.code})
    row = VehicleType(code=body.code, name=body.name, enabled=True)
    db.add(row)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise BusinessError(409, "CODE_CONFLICT", "车型代码已存在", {"code": body.code}) from None
    db.add(
        AuditEvent(
            actor_id=admin.id,
            object_type="VEHICLE_TYPE",
            object_id=str(row.id),
            action="CREATE",
            change_json={
                "before": None,
                "after": {"code": row.code, "name": row.name, "enabled": row.enabled},
            },
            reason="新增车型",
            trace_id=trace_id,
        )
    )
    db.commit()
    db.refresh(row)
    return _vehicle_type_dto(row)


def update_vehicle_type(
    db: Session,
    admin: UserAccount,
    vehicle_type_id: str,
    body: VehicleTypeUpdateRequest,
    trace_id: str,
) -> VehicleTypeChangeResult:
    pk = _to_pk(vehicle_type_id)
    row = db.get(VehicleType, pk) if pk is not None else None
    if row is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "车型不存在")
    before = {"name": row.name, "enabled": row.enabled}
    if body.name is not None:
        row.name = body.name
    if body.enabled is not None:
        row.enabled = body.enabled
    audit = AuditEvent(
        actor_id=admin.id,
        object_type="VEHICLE_TYPE",
        object_id=str(row.id),
        action="UPDATE",
        change_json={
            "before": before,
            "after": {"name": row.name, "enabled": row.enabled},
        },
        reason=body.reason,
        trace_id=trace_id,
    )
    db.add(audit)
    db.flush()
    db.commit()
    return VehicleTypeChangeResult(vehicle_type=_vehicle_type_dto(row), audit_id=str(audit.id))


# ---------------- vehicles ----------------


def _vehicle_dto(vehicle: Vehicle, driver_name: str, type_code: str, type_name: str) -> AdminVehicleDTO:
    return AdminVehicleDTO(
        id=str(vehicle.id),
        driver_id=str(vehicle.driver_id),
        driver_name=driver_name,
        vehicle_type_id=str(vehicle.vehicle_type_id),
        vehicle_type_code=type_code,
        vehicle_type_name=type_name,
        plate_no=vehicle.plate_no,
        approval_status=ReviewStatus(vehicle.approval_status),
        enabled=vehicle.enabled,
        created_at=_aware(vehicle.created_at),
    )


def _load_vehicle_dto(db: Session, vehicle: Vehicle) -> AdminVehicleDTO:
    driver_name = db.scalar(
        select(UserAccount.display_name)
        .join(DriverProfile, DriverProfile.account_id == UserAccount.id)
        .where(DriverProfile.id == vehicle.driver_id)
    )
    kind = db.get(VehicleType, vehicle.vehicle_type_id)
    return _vehicle_dto(vehicle, driver_name or "", kind.code if kind else "", kind.name if kind else "")


def list_vehicles_admin(
    db: Session,
    *,
    driver_id: str | None = None,
    vehicle_type_id: str | None = None,
    approval_status: ReviewStatus | None = None,
    enabled: bool | None = None,
    keyword: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> Page[AdminVehicleDTO]:
    stmt = (
        select(Vehicle, UserAccount.display_name, VehicleType.code, VehicleType.name)
        .join(DriverProfile, DriverProfile.id == Vehicle.driver_id)
        .join(UserAccount, UserAccount.id == DriverProfile.account_id)
        .join(VehicleType, VehicleType.id == Vehicle.vehicle_type_id)
    )
    if driver_id is not None:
        pk = _to_pk(driver_id)
        if pk is None:
            return _empty_page(AdminVehicleDTO, page, page_size)
        stmt = stmt.where(Vehicle.driver_id == pk)
    if vehicle_type_id is not None:
        pk = _to_pk(vehicle_type_id)
        if pk is None:
            return _empty_page(AdminVehicleDTO, page, page_size)
        stmt = stmt.where(Vehicle.vehicle_type_id == pk)
    if approval_status is not None:
        stmt = stmt.where(Vehicle.approval_status == approval_status.value)
    if enabled is not None:
        stmt = stmt.where(Vehicle.enabled == enabled)
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        stmt = stmt.where(Vehicle.plate_no.like(f"%{escaped}%", escape="\\"))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(
        stmt.order_by(Vehicle.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page[AdminVehicleDTO](
        items=[_vehicle_dto(vehicle, name, code, kind_name) for vehicle, name, code, kind_name in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


def _vehicle_in_use(db: Session, vehicle: Vehicle) -> bool:
    profile = db.get(DriverProfile, vehicle.driver_id)
    if profile is not None and profile.online and profile.active_vehicle_id == vehicle.id:
        return True
    active_order = db.scalar(
        select(RideOrder.id)
        .where(RideOrder.vehicle_id == vehicle.id, RideOrder.status.in_(ACTIVE_ORDER_STATUSES))
        .limit(1)
    )
    return active_order is not None


def register_vehicle(
    db: Session, admin: UserAccount, body: VehicleRegisterRequest, trace_id: str
) -> VehicleRegisterResult:
    """Admin-entry vehicle still starts PENDING and needs a review decision to be usable."""
    driver_pk = _to_pk(body.driver_id)
    profile = db.get(DriverProfile, driver_pk) if driver_pk is not None else None
    if profile is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "司机档案不存在")
    kind = _enabled_vehicle_type(db, body.vehicle_type_id)
    if db.scalar(select(Vehicle.id).filter_by(plate_no=body.plate_no)) is not None:
        raise BusinessError(409, "PLATE_IN_USE", "该车牌已被登记", {"plate_no": body.plate_no})
    file_row = auth_files.lookup(db, body.file_id)
    if file_row.owner_id != profile.account_id or not file_row.storage_key.startswith("VEHICLE/"):
        raise BusinessError(422, "INVALID_ARGUMENT", "材料无效：须为司机本人上传的车辆材料")
    vehicle = Vehicle(
        driver_id=profile.id,
        vehicle_type_id=kind.id,
        plate_no=body.plate_no,
        approval_status=ReviewStatus.PENDING.value,
        enabled=True,
    )
    db.add(vehicle)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise BusinessError(409, "PLATE_IN_USE", "该车牌已被登记", {"plate_no": body.plate_no}) from None
    next_no = (
        db.scalar(
            select(func.max(QualificationSubmission.version_no)).filter_by(
                account_id=profile.account_id, material_type=MaterialType.VEHICLE.value
            )
        )
        or 0
    ) + 1
    submission = QualificationSubmission(
        account_id=profile.account_id,
        vehicle_id=vehicle.id,
        material_type=MaterialType.VEHICLE.value,
        file_id=int(body.file_id),
        version_no=next_no,
        status=ReviewStatus.PENDING.value,
    )
    db.add(submission)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=admin.id,
            object_type="VEHICLE",
            object_id=str(vehicle.id),
            action="REGISTER",
            change_json={
                "before": None,
                "after": {
                    "driver_id": str(vehicle.driver_id),
                    "vehicle_type_id": str(vehicle.vehicle_type_id),
                    "plate_no": vehicle.plate_no,
                    "approval_status": vehicle.approval_status,
                    "enabled": vehicle.enabled,
                },
            },
            reason=body.reason or "后台登记车辆",
            trace_id=trace_id,
        )
    )
    db.commit()
    db.refresh(vehicle)
    return VehicleRegisterResult(
        vehicle=_load_vehicle_dto(db, vehicle), submission_id=str(submission.id)
    )


def update_vehicle(
    db: Session,
    admin: UserAccount,
    vehicle_id: str,
    body: VehicleUpdateRequest,
    trace_id: str,
) -> VehicleChangeResult:
    pk = _to_pk(vehicle_id)
    vehicle = db.get(Vehicle, pk) if pk is not None else None
    if vehicle is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "车辆不存在")
    before = {
        "plate_no": vehicle.plate_no,
        "vehicle_type_id": str(vehicle.vehicle_type_id),
        "enabled": vehicle.enabled,
        "approval_status": vehicle.approval_status,
    }
    changing_plate = body.plate_no is not None and body.plate_no != vehicle.plate_no
    changing_type = body.vehicle_type_id is not None and body.vehicle_type_id != str(
        vehicle.vehicle_type_id
    )
    if (changing_plate or changing_type) and _vehicle_in_use(db, vehicle):
        raise BusinessError(409, "VEHICLE_IN_USE", "车辆使用中，不能变更车牌或车型")
    if changing_plate:
        duplicate = db.scalar(
            select(Vehicle.id).where(Vehicle.plate_no == body.plate_no, Vehicle.id != vehicle.id)
        )
        if duplicate is not None:
            raise BusinessError(409, "PLATE_IN_USE", "该车牌已被登记", {"plate_no": body.plate_no})
    if changing_type:
        kind = _enabled_vehicle_type(db, body.vehicle_type_id)
        vehicle.vehicle_type_id = kind.id
    if changing_plate:
        vehicle.plate_no = body.plate_no
    if changing_plate or changing_type:
        # 车牌或车型变化后原审核结论失效，不能借后台更新绕过审核。
        vehicle.approval_status = ReviewStatus.PENDING.value
    if body.enabled is not None:
        if body.enabled and vehicle.approval_status != ReviewStatus.APPROVED.value:
            raise BusinessError(409, "VEHICLE_NOT_APPROVED", "车辆尚未通过审核，不能启用")
        if not body.enabled and vehicle.enabled and _vehicle_in_use(db, vehicle):
            raise BusinessError(409, "VEHICLE_IN_USE", "车辆使用中，不能停用")
        vehicle.enabled = body.enabled
    audit = AuditEvent(
        actor_id=admin.id,
        object_type="VEHICLE",
        object_id=str(vehicle.id),
        action="UPDATE",
        change_json={
            "before": before,
            "after": {
                "plate_no": vehicle.plate_no,
                "vehicle_type_id": str(vehicle.vehicle_type_id),
                "enabled": vehicle.enabled,
                "approval_status": vehicle.approval_status,
            },
        },
        reason=body.reason,
        trace_id=trace_id,
    )
    db.add(audit)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise BusinessError(409, "PLATE_IN_USE", "该车牌已被登记", {"plate_no": body.plate_no}) from None
    db.commit()
    db.refresh(vehicle)
    return VehicleChangeResult(vehicle=_load_vehicle_dto(db, vehicle), audit_id=str(audit.id))


# ---------------- pricing versions ----------------


def _pricing_dto(row: PricingRuleVersion) -> PricingVersionDTO:
    return PricingVersionDTO(
        id=str(row.id),
        vehicle_type_id=str(row.vehicle_type_id),
        version_no=row.version_no,
        base_fare=f"{row.base_fare:.2f}",
        base_distance_km=f"{row.base_distance_km:.3f}",
        base_duration_min=f"{row.base_duration_min:.3f}",
        price_per_km=f"{row.price_per_km:.4f}",
        price_per_min=f"{row.price_per_min:.4f}",
        effective_at=_aware(row.effective_at),
        expires_at=_aware(row.expires_at),
        created_at=_aware(row.created_at),
    )


def create_pricing_version(
    db: Session, admin: UserAccount, body: PricingVersionCreateRequest, trace_id: str
) -> PricingVersionDTO:
    """Append an immutable version; overlapping windows for the same type are rejected."""
    pk = _to_pk(body.vehicle_type_id)
    kind = db.get(VehicleType, pk, with_for_update=True) if pk is not None else None
    if kind is None or not kind.enabled:
        raise BusinessError(422, "VEHICLE_TYPE_UNAVAILABLE", "车型不存在或已停用")
    effective = _as_utc_naive(body.effective_at)
    expires = _as_utc_naive(body.expires_at) if body.expires_at is not None else None
    versions = db.scalars(
        select(PricingRuleVersion)
        .filter_by(vehicle_type_id=kind.id)
        .order_by(PricingRuleVersion.version_no)
    ).all()
    for existing in versions:
        if _overlap(effective, expires, existing.effective_at, existing.expires_at):
            raise BusinessError(
                409,
                "PRICING_OVERLAP",
                "与已有计价版本的有效期重叠",
                {
                    "version_id": str(existing.id),
                    "version_no": existing.version_no,
                    "effective_at": _aware(existing.effective_at).isoformat(),
                    "expires_at": (
                        _aware(existing.expires_at).isoformat()
                        if existing.expires_at is not None
                        else None
                    ),
                },
            )
    next_no = max((row.version_no for row in versions), default=0) + 1
    row = PricingRuleVersion(
        vehicle_type_id=kind.id,
        version_no=next_no,
        base_fare=Decimal(body.base_fare),
        base_distance_km=Decimal(body.base_distance_km),
        base_duration_min=Decimal(body.base_duration_min),
        price_per_km=Decimal(body.price_per_km),
        price_per_min=Decimal(body.price_per_min),
        effective_at=effective,
        expires_at=expires,
    )
    db.add(row)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=admin.id,
            object_type="PRICING_RULE_VERSION",
            object_id=str(row.id),
            action="PUBLISH",
            change_json={
                "before": None,
                "after": {
                    "vehicle_type_id": str(row.vehicle_type_id),
                    "version_no": row.version_no,
                    "base_fare": f"{row.base_fare:.2f}",
                    "base_distance_km": f"{row.base_distance_km:.3f}",
                    "base_duration_min": f"{row.base_duration_min:.3f}",
                    "price_per_km": f"{row.price_per_km:.4f}",
                    "price_per_min": f"{row.price_per_min:.4f}",
                    "effective_at": _aware(row.effective_at).isoformat(),
                    "expires_at": _aware(row.expires_at).isoformat() if row.expires_at else None,
                },
            },
            reason=body.reason or f"发布计价版本 v{next_no}",
            trace_id=trace_id,
        )
    )
    db.commit()
    db.refresh(row)
    return _pricing_dto(row)


def list_pricing_versions(
    db: Session,
    *,
    vehicle_type_id: str | None = None,
    at: datetime | None = None,
    page: int = 1,
    page_size: int = 20,
) -> Page[PricingVersionDTO]:
    stmt = select(PricingRuleVersion)
    if vehicle_type_id is not None:
        pk = _to_pk(vehicle_type_id)
        if pk is None:
            return _empty_page(PricingVersionDTO, page, page_size)
        stmt = stmt.where(PricingRuleVersion.vehicle_type_id == pk)
    if at is not None:
        moment = _as_utc_naive(at)
        stmt = stmt.where(
            PricingRuleVersion.effective_at <= moment,
            or_(PricingRuleVersion.expires_at.is_(None), PricingRuleVersion.expires_at > moment),
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(PricingRuleVersion.vehicle_type_id, PricingRuleVersion.version_no.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return Page[PricingVersionDTO](
        items=[_pricing_dto(row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


def trial_pricing(body: PricingTrialRequest) -> FareDTO:
    """Admin trial uses the shared FareService (same formula as quotes and settlement)."""
    rule = PricingSnapshot(
        id="1",
        vehicle_type_id="1",
        version_no=1,
        base_fare=Decimal(body.base_fare),
        base_distance_km=Decimal(body.base_distance_km),
        base_duration_min=Decimal(body.base_duration_min),
        price_per_km=Decimal(body.price_per_km),
        price_per_min=Decimal(body.price_per_min),
    )
    return FareService().calculate(
        rule,
        Decimal(str(body.distance_m)),
        Decimal(str(body.duration_s)),
        Decimal(body.discount),
    )


# ---------------- promotions ----------------


def _promotion_version_dto(row: PromotionVersion) -> PromotionVersionDTO:
    return PromotionVersionDTO(
        id=str(row.id),
        promotion_id=str(row.promotion_id),
        version_no=row.version_no,
        min_fare=f"{row.min_fare:.2f}",
        discount_amount=f"{row.discount_amount:.2f}",
        per_user_limit=row.per_user_limit,
        vehicle_type_id=str(row.vehicle_type_id) if row.vehicle_type_id is not None else None,
        valid_from=_aware(row.valid_from),
        valid_until=_aware(row.valid_until),
    )


def _promotion_dto(db: Session, promotion: Promotion) -> PromotionAdminDTO:
    versions = db.scalars(
        select(PromotionVersion)
        .filter_by(promotion_id=promotion.id)
        .order_by(PromotionVersion.version_no)
    ).all()
    remaining = max(0, promotion.total_quota - promotion.reserved_count - promotion.used_count)
    return PromotionAdminDTO(
        id=str(promotion.id),
        code=promotion.code,
        name=promotion.name,
        total_quota=promotion.total_quota,
        reserved_count=promotion.reserved_count,
        used_count=promotion.used_count,
        remaining_quota=remaining,
        enabled=promotion.enabled,
        created_at=_aware(promotion.created_at),
        versions=[_promotion_version_dto(row) for row in versions],
    )


def publish_promotion(
    db: Session, admin: UserAccount, body: PromotionPublishRequest, trace_id: str
) -> PromotionAdminDTO:
    """Create a promotion or append a non-overlapping version; quota never drops below usage."""
    valid_from = _as_utc_naive(body.valid_from)
    valid_until = _as_utc_naive(body.valid_until)
    if body.vehicle_type_id is not None:
        pk = _to_pk(body.vehicle_type_id)
        if pk is None or db.get(VehicleType, pk) is None:
            raise BusinessError(422, "INVALID_ARGUMENT", "适用车型不存在")
    if body.promotion_id is not None:
        pk = _to_pk(body.promotion_id)
        promotion = db.get(Promotion, pk, with_for_update=True) if pk is not None else None
        if promotion is None or db.get(CouponIssue, pk) is not None:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "优惠活动不存在")
        if body.total_quota is not None and body.total_quota < (
            promotion.reserved_count + promotion.used_count
        ):
            raise BusinessError(
                409,
                "QUOTA_BELOW_USAGE",
                "总名额不能低于已预留与已核销数量",
                {
                    "reserved_count": promotion.reserved_count,
                    "used_count": promotion.used_count,
                    "total_quota": body.total_quota,
                },
            )
        before = {
            "name": promotion.name,
            "total_quota": promotion.total_quota,
            "enabled": promotion.enabled,
        }
        if body.name is not None:
            promotion.name = body.name
        if body.total_quota is not None:
            promotion.total_quota = body.total_quota
        if body.enabled is not None:
            promotion.enabled = body.enabled
    else:
        if body.code is None or body.name is None or body.total_quota is None:
            raise BusinessError(422, "INVALID_ARGUMENT", "新活动需要 code、name 与 total_quota")
        if db.scalar(select(Promotion.id).filter_by(code=body.code)) is not None:
            raise BusinessError(409, "CODE_CONFLICT", "活动代码已存在", {"code": body.code})
        promotion = Promotion(
            code=body.code,
            name=body.name,
            total_quota=body.total_quota,
            enabled=True if body.enabled is None else body.enabled,
        )
        db.add(promotion)
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            raise BusinessError(409, "CODE_CONFLICT", "活动代码已存在", {"code": body.code}) from None
        before = None
    versions = db.scalars(select(PromotionVersion).filter_by(promotion_id=promotion.id)).all()
    for existing in versions:
        if _overlap(valid_from, valid_until, existing.valid_from, existing.valid_until):
            raise BusinessError(
                409,
                "PROMOTION_OVERLAP",
                "与已有优惠版本的有效期重叠",
                {
                    "version_id": str(existing.id),
                    "version_no": existing.version_no,
                    "valid_from": _aware(existing.valid_from).isoformat(),
                    "valid_until": _aware(existing.valid_until).isoformat(),
                },
            )
    next_no = max((row.version_no for row in versions), default=0) + 1
    version = PromotionVersion(
        promotion_id=promotion.id,
        version_no=next_no,
        min_fare=Decimal(body.min_fare),
        discount_amount=Decimal(body.discount_amount),
        per_user_limit=body.per_user_limit,
        vehicle_type_id=int(body.vehicle_type_id) if body.vehicle_type_id is not None else None,
        valid_from=valid_from,
        valid_until=valid_until,
    )
    db.add(version)
    db.flush()
    db.add(
        AuditEvent(
            actor_id=admin.id,
            object_type="PROMOTION",
            object_id=str(promotion.id),
            action="PUBLISH",
            change_json={
                "before": before,
                "after": {
                    "code": promotion.code,
                    "name": promotion.name,
                    "total_quota": promotion.total_quota,
                    "enabled": promotion.enabled,
                    "version_no": version.version_no,
                    "min_fare": f"{version.min_fare:.2f}",
                    "discount_amount": f"{version.discount_amount:.2f}",
                    "per_user_limit": version.per_user_limit,
                    "vehicle_type_id": (
                        str(version.vehicle_type_id) if version.vehicle_type_id is not None else None
                    ),
                    "valid_from": _aware(version.valid_from).isoformat(),
                    "valid_until": _aware(version.valid_until).isoformat(),
                },
            },
            reason=body.reason or f"发布优惠版本 v{next_no}",
            trace_id=trace_id,
        )
    )
    db.commit()
    db.refresh(promotion)
    return _promotion_dto(db, promotion)


def list_promotions_admin(
    db: Session, *, enabled: bool | None = None, page: int = 1, page_size: int = 20
) -> Page[PromotionAdminDTO]:
    stmt = select(Promotion).where(
        ~select(CouponIssue.promotion_id).where(CouponIssue.promotion_id == Promotion.id).exists()
    )
    if enabled is not None:
        stmt = stmt.where(Promotion.enabled == enabled)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(Promotion.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page[PromotionAdminDTO](
        items=[_promotion_dto(db, row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


def available_promotions(
    db: Session,
    account: UserAccount,
    *,
    vehicle_type_id: str,
    fare: str,
    departure_at: datetime,
) -> list[AvailablePromotionDTO]:
    """Enabled versions valid at departure_at within fare/type conditions and remaining quota."""
    pk = _to_pk(vehicle_type_id)
    kind = db.get(VehicleType, pk) if pk is not None else None
    if kind is None:
        raise BusinessError(422, "INVALID_ARGUMENT", "车型不存在")
    moment = _as_utc_naive(departure_at)
    fare_amount = Decimal(fare)
    rows = db.execute(
        select(PromotionVersion, Promotion)
        .join(Promotion, Promotion.id == PromotionVersion.promotion_id)
        .outerjoin(CouponIssue, CouponIssue.promotion_id == Promotion.id)
        .where(
            or_(CouponIssue.account_id.is_(None), CouponIssue.account_id == account.id),
            Promotion.enabled.is_(True),
            PromotionVersion.valid_from <= moment,
            PromotionVersion.valid_until > moment,
            or_(
                PromotionVersion.vehicle_type_id.is_(None),
                PromotionVersion.vehicle_type_id == kind.id,
            ),
            PromotionVersion.min_fare <= fare_amount,
        )
        .order_by(PromotionVersion.discount_amount.desc(), PromotionVersion.id)
    ).all()
    options: list[AvailablePromotionDTO] = []
    for version, promotion in rows:
        total_left = promotion.total_quota - promotion.reserved_count - promotion.used_count
        if total_left <= 0:
            continue
        quota = db.get(PromotionQuota, (promotion.id, account.id))
        used_by_user = (quota.reserved_count + quota.used_count) if quota is not None else 0
        remaining = min(total_left, version.per_user_limit - used_by_user)
        if remaining <= 0:
            continue
        options.append(
            AvailablePromotionDTO(
                promotion_version_id=str(version.id),
                promotion_id=str(promotion.id),
                code=promotion.code,
                name=promotion.name,
                discount_amount=f"{version.discount_amount:.2f}",
                min_fare=f"{version.min_fare:.2f}",
                per_user_limit=version.per_user_limit,
                remaining_uses=remaining,
                vehicle_type_id=(
                    str(version.vehicle_type_id) if version.vehicle_type_id is not None else None
                ),
                valid_from=_aware(version.valid_from),
                valid_until=_aware(version.valid_until),
            )
        )
    return options
