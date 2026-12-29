from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.driver.models import QualificationSubmission

from . import files, registration
from .document_key import document_cipher
from .models import AdminStaff, IdentityDocument, ProfileAvatar, UserAccount
from .schemas import IdentityReview, IdentitySubmission, Profile, ProfileUpdate
from .service import Principal, identity_status, latest_identity


def review(row: QualificationSubmission) -> IdentityReview:
    return IdentityReview(submission_id=str(row.id), status=row.status, opinion=row.opinion)


def complete(document: IdentityDocument | None, role: str) -> bool:
    return document is not None and (
        role != "DRIVER" or bool(document.driving_file_id and document.vehicle_file_id)
    )


def snapshot(db: Session, account: UserAccount) -> Profile:
    latest = db.scalar(latest_identity(account.id)) if account.role in ("DRIVER", "PASSENGER") else None
    document = db.get(IdentityDocument, latest.id) if latest else None
    if account.role == "DRIVER":
        avatar_id = document.portrait_file_id if document else None
        name = account.real_name or ""
    else:
        avatar = db.get(ProfileAvatar, account.id)
        avatar_id = avatar.file_id if avatar else None
        name = account.display_name
    staff = db.get(AdminStaff, account.id) if account.role == "ADMIN" else None
    return Profile(
        employee_no=staff.employee_no if staff else None,
        department=staff.department if staff else None,
        id=str(account.id),
        role=account.role,
        display_name=name,
        phone=account.phone[:3] + "****" + account.phone[-4:],
        identity_status=identity_status(account, latest),
        identity_review=review(latest) if latest else None,
        identity_details_complete=complete(document, account.role),
        avatar_file_id=str(avatar_id) if avatar_id else None,
    )


def lock_account(db: Session, account_id: int) -> UserAccount:
    # Serialize profile writes before reading related rows on SQLite as well as MySQL.
    db.execute(
        update(UserAccount).where(UserAccount.id == account_id).values(real_name=UserAccount.real_name)
    )
    return db.scalar(
        select(UserAccount)
        .filter_by(id=account_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )


def edit(db: Session, principal: Principal, body: ProfileUpdate) -> Profile:
    if principal.account.role == "ADMIN":
        raise BusinessError(403, "FORBIDDEN", "管理员资料由系统维护")
    if principal.account.role == "DRIVER" and (body.display_name or body.avatar_file_id):
        raise BusinessError(403, "FORBIDDEN", "司机昵称与头像随实名资料更新")
    account = lock_account(db, principal.account.id)
    if change := body.phone_change:
        registration.require_available_phone(db, change.phone, changing=True)
        registration.consume(
            db, change.phone, "CHANGE_PHONE", change.challenge_id, change.code, account.id
        )
        account.phone = change.phone
        try:
            db.flush()
        except IntegrityError:
            db.rollback()
            registration.require_available_phone(db, change.phone, changing=True)
            raise
    if body.avatar_file_id:
        files.get_owned(db, principal, body.avatar_file_id, "AVATAR")
        avatar = db.scalar(select(ProfileAvatar).filter_by(account_id=account.id).with_for_update())
        if avatar is None:
            avatar = ProfileAvatar(account_id=account.id)
            db.add(avatar)
        avatar.file_id = int(body.avatar_file_id)
    if body.display_name:
        account.display_name = body.display_name
    db.commit()
    return snapshot(db, account)


def submit(db: Session, principal: Principal, body: IdentitySubmission) -> IdentityReview:
    role = principal.account.role
    if role not in ("DRIVER", "PASSENGER"):
        raise BusinessError(403, "FORBIDDEN", "仅乘客和司机可提交实名材料")
    driver_files = {
        "portrait_file_id": ("PORTRAIT", body.portrait_file_id),
        "driving_file_id": ("DRIVING", body.driving_file_id),
        "vehicle_file_id": ("VEHICLE", body.vehicle_file_id),
    }
    if any(bool(file_id) != (role == "DRIVER") for _, file_id in driver_files.values()):
        raise BusinessError(
            422, "INVALID_ARGUMENT", "司机须上传本人照片、驾驶证和行驶证，乘客仅需提交身份证件"
        )
    account = lock_account(db, principal.account.id)
    for side in (body.file_id, body.back_file_id):
        files.get_owned(db, principal, side, "IDENTITY")
    attachments = {}
    for field, (purpose, file_id) in driver_files.items():
        if file_id:
            files.get_owned(db, principal, file_id, purpose)
            attachments[field] = int(file_id)

    latest = db.scalar(latest_identity(account.id).with_for_update())
    detail = db.get(IdentityDocument, latest.id) if latest else None
    number = (
        body.document_number.upper() if body.document_type == "RESIDENT_ID" else body.document_number
    )
    cipher = document_cipher()
    if complete(detail, role) and latest.status == "PENDING":
        if (
            latest.file_id == int(body.file_id)
            and detail.real_name == body.real_name
            and detail.document_type == body.document_type
            and detail.back_file_id == int(body.back_file_id)
            and all(getattr(detail, key) == value for key, value in attachments.items())
            and cipher.decrypt(detail.number_ciphertext).decode() == number
        ):
            return review(latest)
        raise BusinessError(409, "STATE_CONFLICT", "已有实名材料待审核")
    if complete(detail, role) and latest.status == "APPROVED":
        raise BusinessError(409, "STATE_CONFLICT", "实名审核已通过")

    row = QualificationSubmission(
        account_id=account.id,
        material_type="IDENTITY",
        file_id=int(body.file_id),
        version_no=latest.version_no + 1 if latest else 1,
        status="PENDING",
    )
    db.add(row)
    db.flush()
    db.add(
        IdentityDocument(
            submission_id=row.id,
            real_name=body.real_name,
            document_type=body.document_type,
            number_ciphertext=cipher.encrypt(number.encode()),
            back_file_id=int(body.back_file_id),
            **attachments,
        )
    )
    account.real_name = body.real_name
    if role == "DRIVER":
        account.display_name = body.real_name
    account.identity_status = "PENDING"
    db.commit()
    return review(row)
