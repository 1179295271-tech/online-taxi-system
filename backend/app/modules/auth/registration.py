from datetime import timedelta
from math import ceil
from secrets import randbelow

from argon2.exceptions import VerificationError
from pydantic import SecretStr
from sqlalchemy import select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.sms.adapter import TestSmsAdapter
from app.modules.driver.models import DriverProfile
from app.modules.order.models import RequestDedup

from .contracts import PhoneChangeSms, SmsChallengeInfo, SmsPort, SmsRequest
from .models import SmsChallenge, UserAccount
from .schemas import RegisteredAccount, Registration
from .service import digest, hasher, utcnow


def reserve_send(db: Session, body: SmsRequest | PhoneChangeSms) -> None:
    now = utcnow()
    key = {"account_scope": body.phone, "action": "SMS_COOLDOWN", "request_key": body.purpose}
    expiry = now + timedelta(seconds=60)
    # Acquire a write lock even for the first request for a phone/purpose pair.
    values = {**key, "payload_digest": digest(body.request_id), "expires_at": now}
    if db.get_bind().dialect.name == "sqlite":
        db.execute(
            sqlite_insert(RequestDedup).values(**values).on_conflict_do_nothing(index_elements=list(key))
        )
    else:
        stmt = mysql_insert(RequestDedup).values(**values)
        db.execute(stmt.on_duplicate_key_update(request_key=stmt.inserted.request_key))
    changed = db.execute(
        update(RequestDedup)
        .filter_by(**key)
        .where(RequestDedup.expires_at <= now)
        .values(expires_at=expiry, payload_digest=digest(body.request_id))
    )
    if not changed.rowcount:
        until = db.scalar(select(RequestDedup.expires_at).filter_by(**key).with_for_update())
        raise BusinessError(
            429,
            "SMS_RATE_LIMITED",
            "请稍后再获取验证码",
            {"retry_after_s": max(1, ceil((until - now).total_seconds()))},
        )


def require_available_phone(db: Session, phone: str, *, changing: bool = False) -> None:
    if db.scalar(select(UserAccount.id).filter_by(phone=phone)) is not None:
        raise BusinessError(
            409,
            "PHONE_IN_USE",
            "该手机号已绑定，请使用其他号码" if changing else "该手机号已注册，请登录",
        )


def issue(
    db: Session, body: SmsRequest | PhoneChangeSms, port: SmsPort, account_id: int | None = None
) -> SmsChallengeInfo:
    require_available_phone(db, body.phone, changing=account_id is not None)
    reserve_send(db, body)
    code = SecretStr(f"{randbelow(1_000_000):06d}")
    now = utcnow()
    challenge = SmsChallenge(
        phone=body.phone,
        account_id=account_id,
        purpose=body.purpose,
        verifier=hasher.hash(code.get_secret_value()),
        sent_at=now,
        expires_at=now + timedelta(minutes=5),
        mode="PENDING",
    )
    db.add(challenge)
    db.commit()
    # Release the rate-limit lock before calling a provider. Only delivered codes can be consumed.
    port.send(body, code)
    simulated = isinstance(port, TestSmsAdapter) and settings.app_env in ("development", "test")
    challenge.mode = "TEST" if simulated else "REAL"
    db.commit()
    return SmsChallengeInfo(
        challenge_id=str(challenge.id),
        expires_in=300,
        test_code=code.get_secret_value() if simulated else None,
    )


def consume(
    db: Session,
    phone: str,
    purpose: str,
    challenge_id: str,
    code: SecretStr,
    account_id: int | None = None,
) -> None:
    invalid = BusinessError(422, "INVALID_SMS_CODE", "验证码错误、已失效或已使用")
    modes = ["REAL"] if settings.app_env == "production" else ["REAL", "TEST"]
    conditions = (
        SmsChallenge.id == int(challenge_id),
        SmsChallenge.phone == phone,
        SmsChallenge.purpose == purpose,
        SmsChallenge.account_id == account_id,
        SmsChallenge.mode.in_(modes),
        SmsChallenge.consumed_at.is_(None),
    )
    row = db.scalar(select(SmsChallenge).where(*conditions, SmsChallenge.expires_at > utcnow()))
    if row is None:
        raise invalid
    try:
        hasher.verify(row.verifier, code.get_secret_value())
    except VerificationError:
        raise invalid from None
    now = utcnow()
    if not db.execute(
        update(SmsChallenge).where(*conditions, SmsChallenge.expires_at > now).values(consumed_at=now)
    ).rowcount:
        raise invalid


def register(db: Session, body: Registration) -> RegisteredAccount:
    password_hash = hasher.hash(body.password.get_secret_value())
    consume(db, body.phone, "REGISTER", body.challenge_id, body.code)
    account = UserAccount(
        phone=body.phone,
        role=body.role,
        password_hash=password_hash,
        display_name=("乘客" if body.role == "PASSENGER" else "司机") + body.phone[-4:],
    )
    db.add(account)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        require_available_phone(db, body.phone)
        raise
    if body.role == "DRIVER":
        db.add(DriverProfile(account_id=account.id))
    db.commit()
    return RegisteredAccount(account_id=str(account.id))
