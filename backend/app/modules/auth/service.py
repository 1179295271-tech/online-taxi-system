import hashlib
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import Select, insert, literal, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.driver.models import QualificationSubmission

from . import login_limit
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


def login(db: Session, credentials: Credentials, peer: str = "unknown") -> SessionInfo:
    login_limit.check_source(db, peer, credentials.phone)
    account = db.scalar(select(UserAccount).filter_by(phone=credentials.phone))
    try:
        password_valid = hasher.verify(
            account.password_hash if account else _dummy, credentials.password.get_secret_value()
        )
    except VerificationError:
        password_valid = False
    login_limit.record_outcome(
        db, credentials.phone, bool(account and password_valid and account.status == "ACTIVE")
    )
    if account is None:
        raise BusinessError(401, "INVALID_CREDENTIALS", "该手机号未注册")
    if not password_valid or account.status != "ACTIVE":
        raise BusinessError(401, "INVALID_CREDENTIALS", "手机号或密码错误")
    token = secrets.token_urlsafe(32)
    issued_at = utcnow()
    expires = issued_at + timedelta(minutes=settings.session_minutes)
    # Atomic issuance also checks for a concurrent disable, phone or credential change.
    issued = db.execute(
        insert(AuthSession.__table__).from_select(
            ["account_id", "session_version", "token_digest", "expires_at", "created_at"],
            select(
                UserAccount.id,
                UserAccount.session_version,
                literal(digest(token)),
                literal(expires),
                literal(issued_at),
            ).where(
                UserAccount.id == account.id,
                UserAccount.phone == credentials.phone,
                UserAccount.password_hash == account.password_hash,
                UserAccount.status == "ACTIVE",
                UserAccount.session_version == account.session_version,
            ),
        )
    )
    if issued.rowcount != 1:
        db.rollback()
        raise BusinessError(401, "INVALID_CREDENTIALS", "账户状态已变化，请重新登录")
    db.commit()
    return SessionInfo(access_token=token, expires_at=expires.replace(tzinfo=UTC), role=account.role)


def resolve(db: Session, token: str) -> Principal:
    session = db.scalar(select(AuthSession).filter_by(token_digest=digest(token)))
    account = db.get(UserAccount, session.account_id, populate_existing=True) if session else None
    return _active_principal(account, session)


def _active_principal(account: UserAccount | None, session: AuthSession | None) -> Principal:
    if not session or session.revoked_at or session.expires_at <= utcnow():
        raise BusinessError(401, "SESSION_EXPIRED", "登录已失效，请重新登录")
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
    def change_account_status(db: Session, account: UserAccount, status: str) -> None:
        """C03 commits the status change, session invalidation and audit together."""
        changed = db.execute(
            update(UserAccount)
            .where(UserAccount.id == account.id, UserAccount.session_version == account.session_version)
            .values(status=status, session_version=UserAccount.session_version + 1)
            .execution_options(synchronize_session=False)
        )
        if changed.rowcount != 1:
            raise BusinessError(409, "STATE_CONFLICT", "账户状态已变化，请刷新后重试")
        db.refresh(account)

    @staticmethod
    def require_active(db: Session, principal: Principal) -> Principal:
        # Current reads also observe revocation in a MySQL repeatable-read transaction.
        account = db.get(
            UserAccount, principal.account.id, populate_existing=True, with_for_update={"read": True}
        )
        session = db.get(
            AuthSession, principal.session.id, populate_existing=True, with_for_update={"read": True}
        )
        if session and session.account_id != principal.account.id:
            raise BusinessError(401, "SESSION_REVOKED", "账户或会话已停用")
        return _active_principal(account, session)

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
