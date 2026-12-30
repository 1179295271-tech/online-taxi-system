"""Deliver committed order events without holding a database connection during HTTP."""

import logging
from collections.abc import Callable
from datetime import timedelta
from http.client import HTTPConnection, HTTPException

from pydantic import ValidationError
from sqlalchemy import func, or_, select, update

from app.core.config import settings
from app.core.http import Result
from app.db.session import SessionLocal
from app.modules.auth.event_transport import DeliveryReceipt, NotifyEvent
from app.modules.auth.service import utcnow
from app.modules.order.models import OutboxEvent

log = logging.getLogger(__name__)


class DeliveryError(Exception):
    """Sanitized reason for leaving an event pending."""


def post_event(notice: NotifyEvent) -> DeliveryReceipt:
    token = settings.internal_events_token
    if not token or not token.get_secret_value().strip():
        raise DeliveryError("missing INTERNAL_EVENTS_TOKEN")
    connection = HTTPConnection("127.0.0.1", settings.internal_events_port, timeout=2)
    try:
        connection.request(
            "POST",
            "/internal/events",
            body=notice.model_dump_json().encode(),
            headers={
                "Authorization": "Bearer " + token.get_secret_value(),
                "Content-Type": "application/json",
            },
        )
        response = connection.getresponse()
        if response.status != 200:
            raise DeliveryError(f"HTTP {response.status}")
        return Result[DeliveryReceipt].model_validate_json(response.read(8192)).data
    except (OSError, HTTPException, ValueError) as exc:
        raise DeliveryError(type(exc).__name__) from None
    finally:
        connection.close()


def publish_pending(
    limit: int, send: Callable[[NotifyEvent], DeliveryReceipt] = post_event
) -> tuple[int, int]:
    """Return newly acknowledged and deferred counts. A lost ack is safe to replay."""
    event = OutboxEvent
    with SessionLocal() as db:
        rows = db.execute(
            select(event.id, event.event_key, event.aggregate_id, event.attempts)
            .where(
                event.published_at.is_(None),
                or_(event.next_attempt_at.is_(None), event.next_attempt_at <= utcnow()),
            )
            .order_by(func.coalesce(event.next_attempt_at, event.created_at), event.id)
            .limit(limit)
        ).all()
    published = deferred = 0
    for row in rows:
        pending = update(event).where(event.id == row.id, event.published_at.is_(None))
        try:
            notice = NotifyEvent(
                event_id=str(row.id), event_key=row.event_key, order_id=str(row.aggregate_id)
            )
            if send(notice).event_id != notice.event_id:
                raise DeliveryError("receipt event_id mismatch")
        except (DeliveryError, ValidationError) as exc:
            delay = min(60, 2 ** min(row.attempts + 1, 6))
            with SessionLocal.begin() as db:
                changed = db.execute(
                    pending.where(event.attempts == row.attempts).values(
                        attempts=event.attempts + 1, next_attempt_at=utcnow() + timedelta(seconds=delay)
                    )
                ).rowcount
            if changed:
                reason = "invalid event identifiers" if isinstance(exc, ValidationError) else str(exc)
                log.warning("Outbox event %s deferred %ss (%s)", row.id, delay, reason)
                deferred += 1
        else:
            with SessionLocal.begin() as db:
                published += db.execute(
                    pending.values(
                        attempts=event.attempts + 1, published_at=utcnow(), next_attempt_at=None
                    )
                ).rowcount
    return published, deferred
