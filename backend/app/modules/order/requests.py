"""Durable command claims shared by D08 ticket decisions and refund intents."""

from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.auth.service import utcnow

from .models import RequestDedup
from .policies import payload_digest


def claim(db: Session, account_id: int, action: str, target: str, body: dict, key: str):
    scope = {"account_scope": str(account_id), "action": action, "request_key": key}
    digest = payload_digest({"target": target, "body": body})
    try:
        row = RequestDedup(
            **scope, payload_digest=digest, status="PROCESSING", expires_at=utcnow() + timedelta(days=7)
        )
        db.add(row)
        db.flush()
        return row, False
    except IntegrityError:
        db.rollback()
        row = db.scalar(
            select(RequestDedup)
            .filter_by(**scope)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        if row is None:
            raise
        if row.payload_digest != digest:
            raise BusinessError(409, "IDEMPOTENCY_CONFLICT", "同一请求键不能用于不同内容")
        if row.result_json is None:
            raise BusinessError(409, "REQUEST_IN_PROGRESS", "请求处理中，请使用原请求键重试")
        return row, True
