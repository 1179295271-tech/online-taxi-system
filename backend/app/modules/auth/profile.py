from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.driver.models import QualificationSubmission

from . import files
from .models import UserAccount
from .schemas import IdentityReview, IdentitySubmission, Profile
from .service import Principal, identity_status, latest_identity


def review(row: QualificationSubmission) -> IdentityReview:
    return IdentityReview(submission_id=str(row.id), status=row.status, opinion=row.opinion)


def snapshot(db: Session, account: UserAccount) -> Profile:
    latest = db.scalar(latest_identity(account.id)) if account.role == "DRIVER" else None
    return Profile(
        id=str(account.id),
        role=account.role,
        display_name=account.display_name,
        phone=account.phone[:3] + "****" + account.phone[-4:],
        identity_status=identity_status(account, latest),
        identity_review=review(latest) if latest else None,
    )


def submit(db: Session, principal: Principal, body: IdentitySubmission) -> IdentityReview:
    account = principal.account
    if account.role != "DRIVER":
        raise BusinessError(403, "FORBIDDEN", "仅司机可提交实名材料")
    # Serialize submissions for this account on MySQL and SQLite before reading the latest version.
    db.execute(
        update(UserAccount).where(UserAccount.id == account.id).values(real_name=UserAccount.real_name)
    )
    account = db.scalar(
        select(UserAccount)
        .filter_by(id=account.id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    files.get_owned(db, principal, body.file_id, "IDENTITY")
    latest = db.scalar(latest_identity(account.id).with_for_update())
    if latest and latest.status == "PENDING":
        if str(latest.file_id) == body.file_id and account.real_name == body.real_name:
            return review(latest)
        raise BusinessError(409, "STATE_CONFLICT", "已有实名材料待审核，请查看审核进度")
    if identity_status(account, latest) == "APPROVED":
        raise BusinessError(409, "STATE_CONFLICT", "实名审核已通过")
    row = QualificationSubmission(
        account_id=account.id,
        material_type="IDENTITY",
        file_id=int(body.file_id),
        version_no=latest.version_no + 1 if latest else 1,
        status="PENDING",
    )
    account.real_name = body.real_name
    account.identity_status = "PENDING"
    db.add(row)
    db.commit()
    return review(row)
