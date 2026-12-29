"""D01 pure policies. Persistence, authorization and row locking arrive in D03+."""

import hashlib
import json
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from pydantic import TypeAdapter

from app.common.contracts import IdempotencyKey

from .schemas import OrderStatus


class OrderEvent(StrEnum):
    TRIGGER = "TRIGGER"
    OFFER = "OFFER"
    ACCEPT = "ACCEPT"
    REJECT = "REJECT"
    OFFER_TIMEOUT = "OFFER_TIMEOUT"
    ARRIVE = "ARRIVE"
    START = "START"
    END = "END"
    APPROVED_TERMINATION = "APPROVED_TERMINATION"
    PAYMENT_CONFIRMED = "PAYMENT_CONFIRMED"
    CANCEL = "CANCEL"
    ACCEPT_DEADLINE = "ACCEPT_DEADLINE"


TRANSITIONS: dict[tuple[OrderStatus, OrderEvent], OrderStatus] = {
    (OrderStatus.SCHEDULED, OrderEvent.TRIGGER): OrderStatus.DISPATCHING,
    (OrderStatus.DISPATCHING, OrderEvent.OFFER): OrderStatus.OFFERED,
    (OrderStatus.DISPATCHING, OrderEvent.ACCEPT): OrderStatus.ACCEPTED,
    (OrderStatus.OFFERED, OrderEvent.ACCEPT): OrderStatus.ACCEPTED,
    (OrderStatus.OFFERED, OrderEvent.REJECT): OrderStatus.DISPATCHING,
    (OrderStatus.OFFERED, OrderEvent.OFFER_TIMEOUT): OrderStatus.DISPATCHING,
    (OrderStatus.ACCEPTED, OrderEvent.ARRIVE): OrderStatus.ARRIVED,
    (OrderStatus.ARRIVED, OrderEvent.START): OrderStatus.IN_TRIP,
    (OrderStatus.IN_TRIP, OrderEvent.END): OrderStatus.WAIT_PAYMENT,
    (OrderStatus.IN_TRIP, OrderEvent.APPROVED_TERMINATION): OrderStatus.WAIT_PAYMENT,
    (OrderStatus.WAIT_PAYMENT, OrderEvent.PAYMENT_CONFIRMED): OrderStatus.COMPLETED,
}
for _state in (
    OrderStatus.SCHEDULED,
    OrderStatus.DISPATCHING,
    OrderStatus.OFFERED,
    OrderStatus.ACCEPTED,
    OrderStatus.ARRIVED,
):
    TRANSITIONS[_state, OrderEvent.CANCEL] = OrderStatus.CANCELLED
for _state in (OrderStatus.DISPATCHING, OrderStatus.OFFERED):
    TRANSITIONS[_state, OrderEvent.ACCEPT_DEADLINE] = OrderStatus.CANCELLED


class StatePolicyError(ValueError):
    code = "STATE_CONFLICT"


def transition(status: OrderStatus, event: OrderEvent) -> OrderStatus:
    """Validate only the transition graph, not role, ownership, timing or evidence."""
    try:
        return TRANSITIONS[status, event]
    except KeyError:
        raise StatePolicyError(f"Event {event} is not allowed from {status}") from None


def require_version(current: int, expected: int) -> None:
    if current != expected:
        raise StatePolicyError("Order version changed; reload the authoritative snapshot")


class DedupStatus(StrEnum):
    PROCESSING = "PROCESSING"
    COMPLETED = "COMPLETED"


class ReplayDecision(StrEnum):
    EXECUTE = "EXECUTE"
    REPLAY = "REPLAY"
    CONFLICT = "CONFLICT"
    IN_PROGRESS = "IN_PROGRESS"


@dataclass(frozen=True)
class IdempotencyScope:
    account_scope: str
    action: str
    request_key: str

    def __post_init__(self):
        if not self.account_scope or len(self.account_scope) > 64:
            raise ValueError("account_scope must fit request_dedup.account_scope")
        if not self.action or len(self.action) > 32:
            raise ValueError("action must fit request_dedup.action")
        TypeAdapter(IdempotencyKey).validate_python(self.request_key)


@dataclass(frozen=True)
class ReplayRecord:
    scope: IdempotencyScope
    payload_digest: str
    status: DedupStatus


def payload_digest(payload: dict[str, Any]) -> str:
    """Hash a validated, JSON-mode command envelope. Include target resource IDs."""
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf8")
    return hashlib.sha256(encoded).hexdigest()


def replay_decision(
    scope: IdempotencyScope, digest: str, existing: ReplayRecord | None
) -> ReplayDecision:
    if existing is None:
        return ReplayDecision.EXECUTE
    if scope != existing.scope:
        raise ValueError("The record must be looked up by the entire idempotency scope")
    if digest != existing.payload_digest:
        return ReplayDecision.CONFLICT
    if existing.status == DedupStatus.PROCESSING:
        return ReplayDecision.IN_PROGRESS
    return ReplayDecision.REPLAY
