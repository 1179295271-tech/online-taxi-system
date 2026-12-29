import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.driver.models import QualificationSubmission

from .models import AuthSession, UserAccount
from .schemas import Credentials, IdentityInfo, SessionInfo

hasher = PasswordHasher()
_dummy = hasher.hash(secrets.token_hex(16))


@dataclass
class Principal:
    account: UserAccount
    session: AuthSession


def utcnow():
    # MySQL DATETIME 与 SQLite 均存储无偏移量的 UTC。
    return datetime.now(UTC).replace(tzinfo=None)


def digest(token: str):
    return hashlib.sha256(token.encode()).hexdigest()


def login(db: Session, credentials: Credentials):
    account = db.scalar(select(UserAccount).filter_by(phone=credentials.phone))
    try:
        password_valid = hasher.verify(
            account.password_hash if account else _dummy, credentials.password.get_secret_value()
        )
    except VerificationError:
        password_valid = False
    if account is None:
        raise BusinessError(401, "INVALID_CREDENTIALS", "该手机号未注册")
    if not password_valid or account.status != "ACTIVE":
        raise BusinessError(401, "INVALID_CREDENTIALS", "手机号或密码错误")
    token = secrets.token_urlsafe(32)
    expires = utcnow() + timedelta(minutes=settings.session_minutes)
    db.add(
        AuthSession(
            account_id=account.id,
            session_version=account.session_version,
            token_digest=digest(token),
            expires_at=expires,
        )
    )
    db.commit()
    return SessionInfo(access_token=token, expires_at=expires.replace(tzinfo=UTC), role=account.role)


def resolve(db: Session, token: str) -> Principal:
    session = db.scalar(select(AuthSession).filter_by(token_digest=digest(token)))
    return _active_principal(db, session)


def _active_principal(db: Session, session: AuthSession | None) -> Principal:
    if not session or session.revoked_at or session.expires_at <= utcnow():
        raise BusinessError(401, "SESSION_EXPIRED", "登录已失效，请重新登录")
    account = db.get(UserAccount, session.account_id, populate_existing=True)
    if not account or account.status != "ACTIVE" or session.session_version != account.session_version:
        raise BusinessError(401, "SESSION_REVOKED", "账户或会话已停用")
    return Principal(account, session)


def latest_identity(account_id: int) -> Select:
    return (
        select(QualificationSubmission)
        .filter_by(account_id=account_id, material_type="IDENTITY")
        .order_by(QualificationSubmission.version_no.desc(), QualificationSubmission.id.desc())
        .limit(1)
    )


def identity_status(account: UserAccount, latest: QualificationSubmission | None) -> str:
    if account.role == "PASSENGER" and latest is None:
        return "NOT_REQUIRED"
    return latest.status if latest else account.identity_status


class IdentityService:
    @staticmethod
    def require_active(db: Session, principal: Principal) -> Principal:
        session = db.get(AuthSession, principal.session.id, populate_existing=True)
        return _active_principal(db, session)

    @staticmethod
    def current_user(db: Session, principal: Principal) -> IdentityInfo:
        account = IdentityService.require_active(db, principal).account
        latest = (
            db.scalar(latest_identity(account.id)) if account.role in ("DRIVER", "PASSENGER") else None
        )
        return IdentityInfo(
            account_id=str(account.id),
            role=account.role,
            identity_status=identity_status(account, latest),
        )

    @staticmethod
    def require_identity(db: Session, principal: Principal) -> IdentityInfo:
        identity = IdentityService.current_user(db, principal)
        if identity.role != "PASSENGER" and identity.identity_status != "APPROVED":
            raise BusinessError(403, "IDENTITY_REQUIRED", "此操作需要已通过的实名审核")
        return identity
