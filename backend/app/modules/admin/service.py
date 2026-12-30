"""C02/C03 admin services: rule catalog, qualification review and account administration."""

from datetime import UTC, datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.http import BusinessError, Page
from app.modules.admin.models import (
    AuditEvent,
    PricingRuleVersion,
    PromotionVersion,
    VehicleType,
)
from app.modules.admin.schemas import (
    AccountDetailDTO,
    AccountDTO,
    AccountStatusChangeRequest,
    AccountStatusChangeResult,
    PromotionSnapshot,
    QualificationReviewCommand,
    QualificationReviewDTO,
    VehicleTypeDTO,
)
from app.modules.auth.models import IdentityDocument, UserAccount
from app.modules.auth.schemas import Role
from app.modules.auth.service import IdentityService, identity_status, latest_identity, utcnow
from app.modules.driver.models import DriverProfile, QualificationSubmission, Vehicle
from app.modules.driver.schemas import MaterialType, QualificationSubmissionDTO, ReviewStatus
from app.modules.driver.service import submission_dto
from app.modules.order.ports import PricingSnapshot


class PricingRuleUnavailable(LookupError):
    """No pricing version exists for the requested vehicle type, rule id or departure time."""


class PromotionRuleUnavailable(LookupError):
    """No promotion version exists for the requested id."""


def _as_utc_naive(moment: datetime) -> datetime:
    # MySQL DATETIME 与 SQLite 均存储无偏移量的 UTC。
    if moment.tzinfo is not None:
        return moment.astimezone(UTC).replace(tzinfo=None)
    return moment


def _to_pk(value: str) -> int | None:
    text = str(value)
    return int(text) if text.isdigit() and int(text) > 0 else None


def _snapshot(row: PricingRuleVersion) -> PricingSnapshot:
    return PricingSnapshot(
        id=str(row.id),
        vehicle_type_id=str(row.vehicle_type_id),
        version_no=row.version_no,
        base_fare=row.base_fare,
        base_distance_km=row.base_distance_km,
        base_duration_min=row.base_duration_min,
        price_per_km=row.price_per_km,
        price_per_min=row.price_per_min,
    )


class RuleCatalogService:
    """Read-only catalog consumed by D02 quotes and B03 page (admin.ports.RuleCatalogService)."""

    def vehicle_types(self, db: Session) -> list[VehicleTypeDTO]:
        rows = db.scalars(select(VehicleType).filter_by(enabled=True).order_by(VehicleType.id))
        return [
            VehicleTypeDTO(id=str(row.id), code=row.code, name=row.name, enabled=row.enabled)
            for row in rows
        ]

    def pricing_at(self, db: Session, vehicle_type_id: str, departure_at: datetime) -> PricingSnapshot:
        pk = _to_pk(vehicle_type_id)
        if pk is None:
            raise PricingRuleUnavailable(vehicle_type_id)
        moment = _as_utc_naive(departure_at)
        row = db.scalars(
            select(PricingRuleVersion)
            .filter(
                PricingRuleVersion.vehicle_type_id == pk,
                PricingRuleVersion.effective_at <= moment,
                or_(
                    PricingRuleVersion.expires_at.is_(None),
                    PricingRuleVersion.expires_at > moment,
                ),
            )
            .order_by(PricingRuleVersion.version_no.desc())
            .limit(1)
        ).first()
        if row is None:
            raise PricingRuleUnavailable(vehicle_type_id)
        return _snapshot(row)

    def pricing_version(self, db: Session, pricing_rule_id: str) -> PricingSnapshot:
        pk = _to_pk(pricing_rule_id)
        row = db.get(PricingRuleVersion, pk) if pk is not None else None
        if row is None:
            raise PricingRuleUnavailable(pricing_rule_id)
        return _snapshot(row)

    def promotion_version(self, db: Session, promotion_version_id: str) -> PromotionSnapshot:
        pk = _to_pk(promotion_version_id)
        row = db.get(PromotionVersion, pk) if pk is not None else None
        if row is None:
            raise PromotionRuleUnavailable(promotion_version_id)
        return PromotionSnapshot(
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


rule_catalog = RuleCatalogService()


# ---------------- C03 qualification review and account administration ----------------


def _aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _conflict(row: QualificationSubmission, message: str = "审核状态已变化，请刷新") -> BusinessError:
    return BusinessError(
        409,
        "STATE_CONFLICT",
        message,
        {"submission_id": str(row.id), "version_no": row.version_no, "status": row.status},
    )


def _claimed_submission(db: Session, submission_id: str) -> QualificationSubmission:
    pk = _to_pk(submission_id)
    row = db.get(QualificationSubmission, pk) if pk is not None else None
    if row is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "审核记录不存在")
    return row


def _is_latest(db: Session, row: QualificationSubmission) -> bool:
    latest_id = db.scalar(
        select(QualificationSubmission.id)
        .filter_by(account_id=row.account_id, material_type=row.material_type)
        .order_by(QualificationSubmission.version_no.desc(), QualificationSubmission.id.desc())
        .limit(1)
    )
    return latest_id == row.id


def _complete_identity(db: Session, row: QualificationSubmission) -> bool:
    document = db.get(IdentityDocument, row.id)
    return document is not None and all(
        getattr(document, field) is not None
        for field in ("portrait_file_id", "driving_file_id", "vehicle_file_id")
    )


def list_qualifications(
    db: Session,
    *,
    material_type: MaterialType | None = None,
    status: ReviewStatus | None = None,
    role: Role | None = None,
    page: int = 1,
    page_size: int = 20,
) -> Page[QualificationSubmissionDTO]:
    stmt = select(QualificationSubmission)
    if role is not None:
        stmt = stmt.join(UserAccount, UserAccount.id == QualificationSubmission.account_id).where(
            UserAccount.role == role.value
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


def claim_qualification(
    db: Session, admin: UserAccount, submission_id: str
) -> QualificationSubmissionDTO:
    """受理：记录待审件的经办人 (reviewer_id)，审核员之后才能读取材料文件。"""
    row = _claimed_submission(db, submission_id)
    if row.status != ReviewStatus.PENDING.value or not _is_latest(db, row):
        raise _conflict(row)
    if row.reviewer_id is None:
        row.reviewer_id = admin.id
        db.commit()
        db.refresh(row)
    elif row.reviewer_id != admin.id:
        raise _conflict(row, "其他审核人已受理该记录")
    return submission_dto(row)


def review_qualification(
    db: Session, admin: UserAccount, command: QualificationReviewCommand, trace_id: str
) -> QualificationReviewDTO:
    row = _claimed_submission(db, command.submission_id)
    if (
        row.status != ReviewStatus.PENDING.value
        or row.version_no != command.version_no
        or not _is_latest(db, row)
    ):
        raise _conflict(row)
    if row.reviewer_id is not None and row.reviewer_id != admin.id:
        raise _conflict(row, "其他审核人已受理该记录")
    account = db.get(UserAccount, row.account_id)
    if account is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "账户不存在")
    decision = command.decision.value
    if (
        decision == ReviewStatus.APPROVED.value
        and row.material_type == MaterialType.IDENTITY.value
        and account.role == Role.DRIVER.value
        and not _complete_identity(db, row)
    ):
        raise BusinessError(
            409,
            "STATE_CONFLICT",
            "证据缺失，实名材料不完整",
            {"submission_id": str(row.id), "version_no": row.version_no, "status": row.status},
        )
    before = {"status": row.status, "version_no": row.version_no}
    row.status = decision
    row.reviewer_id = admin.id
    row.reviewed_at = utcnow()
    row.opinion = command.opinion
    profile = db.scalar(select(DriverProfile).filter_by(account_id=account.id))
    identity = None
    driver_status = None
    vehicle_status = None
    if row.material_type == MaterialType.IDENTITY.value:
        account.identity_status = decision
        identity = ReviewStatus(decision)
        if profile is not None:
            profile.qualification_status = decision
            if decision != ReviewStatus.APPROVED.value:
                profile.online = False
    elif row.material_type == MaterialType.VEHICLE.value and row.vehicle_id is not None:
        vehicle = db.get(Vehicle, row.vehicle_id)
        if vehicle is not None:
            vehicle.approval_status = decision
            vehicle_status = ReviewStatus(vehicle.approval_status)
    if profile is not None:
        driver_status = ReviewStatus(profile.qualification_status)
    db.add(
        AuditEvent(
            actor_id=admin.id,
            object_type="QUALIFICATION_SUBMISSION",
            object_id=str(row.id),
            action="REVIEW_" + decision,
            change_json={
                "before": before,
                "after": {"status": row.status, "version_no": row.version_no},
            },
            reason=(command.opinion or ("审核通过" if decision == "APPROVED" else "审核驳回"))[:500],
            trace_id=trace_id,
        )
    )
    db.commit()
    db.refresh(row)
    return QualificationReviewDTO(
        submission=submission_dto(row),
        identity_status=identity,
        driver_qualification_status=driver_status,
        vehicle_approval_status=vehicle_status,
    )


def _account_identity(db: Session, account: UserAccount) -> str:
    latest = db.scalar(latest_identity(account.id)) if account.role in ("DRIVER", "PASSENGER") else None
    return identity_status(account, latest)


def _account_dto(db: Session, account: UserAccount) -> AccountDTO:
    return AccountDTO(
        id=str(account.id),
        role=account.role,
        display_name=account.display_name,
        phone_masked=account.phone[:3] + "****" + account.phone[-4:],
        status=account.status,
        identity_status=_account_identity(db, account),
        created_at=_aware(account.created_at),
    )


def list_accounts(
    db: Session,
    *,
    keyword: str | None = None,
    role: Role | None = None,
    status: str | None = None,
    page: int = 1,
    page_size: int = 20,
) -> Page[AccountDTO]:
    stmt = select(UserAccount)
    if keyword:
        escaped = keyword.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        stmt = stmt.where(
            or_(
                UserAccount.phone.like(like, escape="\\"),
                UserAccount.display_name.like(like, escape="\\"),
            )
        )
    if role is not None:
        stmt = stmt.where(UserAccount.role == role.value)
    if status is not None:
        stmt = stmt.where(UserAccount.status == status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(UserAccount.id).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page[AccountDTO](
        items=[_account_dto(db, row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


def get_account(db: Session, account_id: str) -> AccountDetailDTO:
    pk = _to_pk(account_id)
    account = db.get(UserAccount, pk) if pk is not None else None
    if account is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "账户不存在")
    profile = db.scalar(select(DriverProfile).filter_by(account_id=account.id))
    base = _account_dto(db, account)
    return AccountDetailDTO(
        **base.model_dump(),
        driver_id=str(profile.id) if profile is not None else None,
        qualification_status=(
            ReviewStatus(profile.qualification_status) if profile is not None else None
        ),
        online=profile.online if profile is not None else None,
    )


def change_account_status(
    db: Session,
    admin: UserAccount,
    account_id: str,
    body: AccountStatusChangeRequest,
    trace_id: str,
) -> AccountStatusChangeResult:
    pk = _to_pk(account_id)
    account = db.get(UserAccount, pk) if pk is not None else None
    if account is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "账户不存在")
    before = account.status
    IdentityService.change_account_status(db, account, body.status.value)
    audit = AuditEvent(
        actor_id=admin.id,
        object_type="USER_ACCOUNT",
        object_id=str(account.id),
        action="ACCOUNT_STATUS",
        change_json={"before": {"status": before}, "after": {"status": account.status}},
        reason=body.reason,
        trace_id=trace_id,
    )
    db.add(audit)
    db.flush()
    db.commit()
    return AccountStatusChangeResult(
        account_id=str(account.id), status=body.status, audit_id=str(audit.id)
    )
