"""Order-scoped notifications shared by API processes through committed delivery receipts."""

from typing import Literal

from pydantic import Field, SecretStr
from sqlalchemy import func, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.common.contracts import ContractModel, Identifier
from app.core.http import BusinessError
from app.db.session import SessionLocal
from app.modules.order.models import OutboxEvent, RideOrder
from app.modules.order.read import owned, pk

from .models import EventDelivery, UserAccount
from .service import resolve


class Authenticate(ContractModel):
    type: Literal["authenticate"]
    access_token: SecretStr = Field(min_length=1, max_length=512)


class SubscribeOrder(ContractModel):
    type: Literal["subscribe_order"]
    order_id: Identifier


class NotifyEvent(ContractModel):
    event_id: Identifier
    event_key: str = Field(min_length=1, max_length=100)
    order_id: Identifier


class DeliveryReceipt(ContractModel):
    event_id: Identifier
    delivery_id: Identifier


def publish(db: Session, notice: NotifyEvent) -> DeliveryReceipt:
    order_id = pk(db, notice.order_id)
    event_id = pk(db, notice.event_id)
    # InnoDB assigns auto IDs before commit. Serialize publishers for the same order
    # so a subscriber's cursor cannot skip an earlier, still-uncommitted receipt.
    db.execute(select(RideOrder.id).where(RideOrder.id == order_id).with_for_update()).first()
    event = db.get(OutboxEvent, event_id)
    if not event or event.aggregate_id != order_id or event.event_key != notice.event_key:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "未找到匹配的订单事件")

    lookup = select(EventDelivery.id).filter_by(event_id=event_id)
    delivery_id = db.scalar(lookup)
    if delivery_id is None:
        if db.get_bind().dialect.name == "sqlite":
            # SQLite serializes writers but has no SELECT FOR UPDATE.
            db.execute(
                sqlite_insert(EventDelivery)
                .values(order_id=order_id, event_id=event_id)
                .on_conflict_do_nothing(index_elements=["event_id"])
            )
            delivery_id = db.scalar(lookup)
        else:
            row = EventDelivery(order_id=order_id, event_id=event_id)
            db.add(row)
            db.flush()
            delivery_id = row.id
    db.commit()
    return DeliveryReceipt(event_id=str(event_id), delivery_id=str(delivery_id))


def check_session(db: Session, token: str) -> UserAccount:
    account = resolve(db, token).account
    if account.role not in ("PASSENGER", "DRIVER"):
        raise BusinessError(403, "FORBIDDEN", "仅司乘可订阅本人订单")
    return account


def poll(token: str, order_id: str | None, cursor: int | None) -> tuple[int, list[dict]]:
    """A new transaction observes revocation, reassignment and receipts on every poll."""
    with SessionLocal() as db:
        account = check_session(db, token)
        if order_id is None:
            return 0, []
        order = owned(db, account, db.get(RideOrder, pk(db, order_id)))
        scope = EventDelivery.order_id == order.id
        if cursor is None:
            # Subscribe first, then let the client fetch its authoritative snapshot.
            latest = db.scalar(select(func.max(EventDelivery.id)).where(scope)) or 0
            return latest, [{"type": "resync_required", "order_id": order_id, "version": order.version}]
        rows = db.execute(
            select(EventDelivery.id, OutboxEvent)
            .join(OutboxEvent, EventDelivery.event_id == OutboxEvent.id)
            .where(scope, EventDelivery.id > cursor)
            .order_by(EventDelivery.id)
            .limit(32)
        )
        messages = []
        latest = cursor
        for delivery_id, event in rows:
            latest = delivery_id
            kind = event.event_type
            if kind not in ("order_changed", "driver_position", "payment_changed"):
                kind = "resync_required"
            # Hints never carry raw Outbox data, locations, payment or identity information.
            payload = event.payload_json
            version = payload.get("version") if isinstance(payload, dict) else None
            if type(version) is not int or version < 0:
                kind, version = "resync_required", order.version
            messages.append(
                {
                    "type": kind,
                    "order_id": order_id,
                    "event_id": str(event.id),
                    "event_key": event.event_key,
                    "version": version,
                }
            )
        return latest, messages
