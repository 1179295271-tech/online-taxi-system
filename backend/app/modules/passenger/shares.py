"""Owner-only share management and the public, allow-listed trip view."""

import os
import re
from datetime import timedelta
from pathlib import Path
from secrets import token_urlsafe
from tempfile import NamedTemporaryFile

from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError, Page
from app.modules.auth.schemas import Role
from app.modules.auth.service import IdentityService, Principal, digest, utcnow
from app.modules.intelligent.models import RouteQuote
from app.modules.order.models import RequestDedup, RideOrder, TripSample
from app.modules.order.read import aware, owned, pk
from app.modules.order.service import lock

from .models import TripShare
from .schemas import PublicTrip, ShareInfo, ShareLink


def _receipt_cipher() -> Fernet:
    # A separate key protects only the replay copy. Public lookups need just a digest.
    if settings.trip_share_key:
        try:
            return Fernet(settings.trip_share_key.get_secret_value())
        except ValueError:
            pass
    elif settings.app_env != "production":
        root = settings.private_file_root
        root.mkdir(parents=True, exist_ok=True)
        key = root / ".trip-share.key"
        if not key.exists():
            with NamedTemporaryFile(dir=root, delete=False) as tmp:
                tmp.write(Fernet.generate_key())
            try:
                os.link(tmp.name, key)
            except FileExistsError:
                pass
            finally:
                Path(tmp.name).unlink()
        return Fernet(key.read_bytes())
    raise BusinessError(503, "SHARE_UNAVAILABLE", "分享服务暂不可用")


def _owner(db: Session, user: Principal, order_id: str, *, write: bool = False) -> RideOrder:
    account = IdentityService.require_active(db, user).account
    if account.role != Role.PASSENGER:
        raise BusinessError(403, "FORBIDDEN", "仅乘客可管理本人的行程分享")
    target = pk(db, order_id)
    return owned(db, account, lock(db, RideOrder, target) if write else db.get(RideOrder, target))


def _info(row: TripShare) -> ShareInfo:
    return ShareInfo(
        share_id=str(row.id), created_at=aware(row.created_at), expires_at=aware(row.expires_at)
    )


def _missing():
    return BusinessError(404, "RESOURCE_NOT_FOUND", "分享链接无效或已失效")


def create(db: Session, user: Principal, order_id: str, key: str) -> ShareLink:
    scope = {"account_scope": str(user.account.id), "action": "trip.share", "request_key": key}
    body_digest = digest(order_id)
    try:
        record = RequestDedup(
            **scope,
            payload_digest=body_digest,
            status="PROCESSING",
            expires_at=utcnow() + timedelta(days=7),
        )
        try:
            db.add(record)
            db.flush()
        except IntegrityError:
            db.rollback()
            record = db.scalar(select(RequestDedup).filter_by(**scope).with_for_update())
            if not record:
                raise
            order = _owner(db, user, order_id, write=True)
            if body_digest != record.payload_digest:
                raise BusinessError(409, "IDEMPOTENCY_CONFLICT", "请求键已用于其他订单")
            if record.status != "COMPLETED":
                raise BusinessError(409, "REQUEST_IN_PROGRESS", "请重试原分享请求")
            receipt = record.result_json
            row = lock(db, TripShare, int(receipt["share_id"]))
            if not row or row.order_id != order.id or row.revoked_at or row.expires_at <= utcnow():
                raise _missing()
            try:
                token = _receipt_cipher().decrypt(receipt["sealed"]).decode("ascii")
            except InvalidToken:
                raise BusinessError(409, "SHARE_RECREATE", "请撤销旧链接并重新创建") from None
        else:
            order = _owner(db, user, order_id, write=True)
            now = utcnow()
            now = now.replace(microsecond=now.microsecond // 1000 * 1000)
            token = token_urlsafe(32)
            row = TripShare(
                order_id=order.id,
                token_digest=digest(token),
                created_at=now,
                expires_at=now + timedelta(hours=24),
            )
            db.add(row)
            db.flush()
            record.status = "COMPLETED"
            record.result_json = {
                "share_id": str(row.id),
                "sealed": _receipt_cipher().encrypt(token.encode("ascii")).decode("ascii"),
            }
        # Fragment is never sent with the browser's HTML request or its Referer.
        result = ShareLink(**_info(row).model_dump(), url="/share#" + token)
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def active(db: Session, user: Principal, order_id: str, page: int) -> Page[ShareInfo]:
    order = _owner(db, user, order_id)
    where = (
        TripShare.order_id == order.id,
        TripShare.revoked_at.is_(None),
        TripShare.expires_at > utcnow(),
    )
    count = db.scalar(select(func.count(TripShare.id)).where(*where))
    rows = db.scalars(
        select(TripShare).where(*where).order_by(TripShare.id.desc()).offset((page - 1) * 20).limit(20)
    )
    return Page[ShareInfo](items=[_info(row) for row in rows], page=page, page_size=20, total=count)


def revoke(db: Session, user: Principal, order_id: str, share_id: str) -> bool:
    order = _owner(db, user, order_id, write=True)
    row = db.scalar(
        select(TripShare).filter_by(id=pk(db, share_id), order_id=order.id).with_for_update()
    )
    if row is None:
        raise _missing()
    if row.revoked_at is None:
        row.revoked_at = utcnow()
    db.commit()
    return True


def public_trip(db: Session, token: str) -> PublicTrip:
    if not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise _missing()
    # Never serialize the complete OrderDTO or a freely entered name/address here.
    pair = db.execute(
        select(TripShare, RideOrder)
        .join(RideOrder, RideOrder.id == TripShare.order_id)
        .where(
            TripShare.token_digest == digest(token),
            TripShare.revoked_at.is_(None),
            TripShare.expires_at > utcnow(),
        )
    ).one_or_none()
    if pair is None:
        raise _missing()
    row, order = pair
    quote = db.get(RouteQuote, order.quote_id)
    from app.modules.intelligent.models import DemoJourney

    simulated = (
        db.get(DemoJourney, order.id) is not None
        or bool(quote.locations_json.get("synthetic"))
        or db.scalar(select(TripSample.id).filter_by(order_id=order.id, source="SIMULATED").limit(1))
        is not None
    )
    return PublicTrip(
        status=order.status,
        order_type=order.order_type,
        created_at=aware(order.created_at),
        started_at=aware(order.started_at),
        ended_at=aware(order.ended_at),
        appointment_at=aware(order.appointment_at),
        expires_at=aware(row.expires_at),
        simulated=simulated,
    )
