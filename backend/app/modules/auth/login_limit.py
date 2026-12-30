"""Reserve before password verification. All workers use the same database quota."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import ceil
from secrets import randbelow

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError

from .models import LoginWindow


def scope(kind: str, value: str) -> str:
    return sha256(f"{kind}:{value}".encode()).hexdigest()


def reserve(db: Session, phone: str, peer: str) -> tuple[str, datetime]:
    # Occasional indexed cleanup keeps one-off phone numbers and source addresses bounded.
    if randbelow(128) == 0:
        cutoff = datetime.now(UTC).replace(tzinfo=None) - timedelta(days=1)
        db.execute(delete(LoginWindow).where(LoginWindow.expires_at < cutoff))
        db.commit()
    # A fixed order and an insert-or-lock protect concurrent first requests as well.
    for key, limit in (
        (scope("peer", peer), settings.login_source_limit),
        (scope("phone", phone), settings.login_phone_limit),
    ):
        values = {"scope": key, "attempts": 0, "expires_at": datetime(1970, 1, 1)}
        if db.get_bind().dialect.name == "sqlite":
            db.execute(sqlite_insert(LoginWindow).values(**values).on_conflict_do_nothing())
        else:
            stmt = mysql_insert(LoginWindow).values(**values)
            db.execute(stmt.on_duplicate_key_update(scope=stmt.inserted.scope))
        row = db.scalars(select(LoginWindow).filter_by(scope=key).with_for_update()).one()
        now = datetime.now(UTC).replace(tzinfo=None)
        if row.expires_at <= now:
            row.attempts = 0
            row.expires_at = now + timedelta(seconds=settings.login_window_seconds)
        if row.attempts >= limit:
            wait = max(1, ceil((row.expires_at - now).total_seconds()))
            db.commit()  # Requests denied by the phone quota still consume a source slot.
            raise BusinessError(
                429,
                "LOGIN_RATE_LIMITED",
                f"登录尝试过于频繁，请在 {wait} 秒后重试",
                {"retry_after_s": wait},
            )
        row.attempts += 1
    reservation = (key, row.expires_at)
    db.commit()
    return reservation


def release_success(db: Session, reservation: tuple[str, datetime]) -> None:
    # Release only this attempt, never another attempt or a later window.
    key, expiry = reservation
    db.execute(
        update(LoginWindow)
        .where(LoginWindow.scope == key, LoginWindow.expires_at == expiry, LoginWindow.attempts > 0)
        .values(attempts=LoginWindow.attempts - 1)
    )
