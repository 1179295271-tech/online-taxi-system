"""Reserve before password verification. All workers use the same database quota."""

from datetime import UTC, datetime, timedelta
from hashlib import sha256
from math import ceil
from secrets import randbelow

from sqlalchemy import delete, select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError

from .models import LoginWindow


def scope(kind: str, value: str) -> str:
    return sha256(f"{kind}:{value}".encode()).hexdigest()


def now_utc() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def lock_window(db: Session, key: str) -> LoginWindow:
    values = {"scope": key, "attempts": 0, "expires_at": datetime(1970, 1, 1)}
    if db.get_bind().dialect.name == "sqlite":
        db.execute(sqlite_insert(LoginWindow).values(**values).on_conflict_do_nothing())
    else:
        stmt = mysql_insert(LoginWindow).values(**values)
        db.execute(stmt.on_duplicate_key_update(scope=stmt.inserted.scope))
    return db.scalars(
        select(LoginWindow)
        .filter_by(scope=key)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).one()


def limited(until: datetime, now: datetime, scope_name: str) -> BusinessError:
    wait = max(1, ceil((until - now).total_seconds()))
    return BusinessError(
        429,
        "LOGIN_RATE_LIMITED",
        f"操作频繁，请在 {wait} 秒后重试",
        {"retry_after_s": wait, "scope": scope_name},
    )


def check_source(db: Session, peer: str, phone: str) -> None:
    if randbelow(128) == 0:
        db.execute(delete(LoginWindow).where(LoginWindow.expires_at < now_utc() - timedelta(days=1)))
        db.commit()
    row = lock_window(db, scope("peer", peer))
    now = now_utc()
    if row.expires_at <= now:
        row.attempts = 0
        row.expires_at = now + timedelta(seconds=settings.login_window_seconds)
    if row.attempts >= settings.login_source_limit:
        raise limited(row.expires_at, now, "source")
    row.attempts += 1
    db.commit()
    # Skip password verification when already locked. Recheck under lock before issuing a token.
    until = db.scalar(select(LoginWindow.blocked_until).filter_by(scope=scope("phone", phone)))
    if until and until > now:
        raise limited(until, now, "phone")


def record_outcome(db: Session, phone: str, valid: bool) -> None:
    row = lock_window(db, scope("phone", phone))
    now = now_utc()
    if row.blocked_until and row.blocked_until > now:
        raise limited(row.blocked_until, now, "phone")
    cutoff = (now - timedelta(seconds=settings.login_failure_window_seconds)).isoformat(
        timespec="microseconds"
    )
    recent = [t for t in (row.failure_times or []) if t > cutoff]
    if len(recent) >= settings.login_phone_limit:
        row.blocked_until = now + timedelta(seconds=settings.login_cooldown_seconds)
        row.expires_at = row.blocked_until
        row.failure_times = []
        error = limited(row.blocked_until, now, "phone")
        db.commit()
        raise error
    row.blocked_until = None
    row.expires_at = now + timedelta(seconds=settings.login_failure_window_seconds)
    row.failure_times = [] if valid else [*recent, now.isoformat(timespec="microseconds")]
    if not valid:
        db.commit()
    # On success, reset the streak in the same transaction that creates the session.
