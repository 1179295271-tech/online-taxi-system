"""Pure policy tests do not claim database concurrency or authorization coverage."""

import pytest
from pydantic import ValidationError

from app.modules.order.policies import (
    TRANSITIONS,
    DedupStatus,
    IdempotencyScope,
    OrderEvent,
    ReplayDecision,
    ReplayRecord,
    StatePolicyError,
    payload_digest,
    replay_decision,
    require_version,
    transition,
)
from app.modules.order.schemas import OrderStatus


def test_instant_trip_state_chain():
    state = OrderStatus.DISPATCHING
    for event in (
        OrderEvent.ACCEPT,
        OrderEvent.ARRIVE,
        OrderEvent.START,
        OrderEvent.END,
        OrderEvent.PAYMENT_CONFIRMED,
    ):
        state = transition(state, event)
    assert state == OrderStatus.COMPLETED


def test_reservation_offer_and_rejection():
    state = transition(OrderStatus.SCHEDULED, OrderEvent.TRIGGER)
    assert transition(state, OrderEvent.OFFER) == OrderStatus.OFFERED
    for event in (OrderEvent.REJECT, OrderEvent.OFFER_TIMEOUT):
        assert transition(OrderStatus.OFFERED, event) == OrderStatus.DISPATCHING


@pytest.mark.parametrize("status", [OrderStatus.COMPLETED, OrderStatus.CANCELLED])
@pytest.mark.parametrize("event", list(OrderEvent))
def test_terminal_states_never_transition(status, event):
    with pytest.raises(StatePolicyError):
        transition(status, event)


def test_trip_cannot_be_cancelled_or_completed_without_payment():
    for state, event in [
        (OrderStatus.IN_TRIP, OrderEvent.CANCEL),
        (OrderStatus.ACCEPTED, OrderEvent.START),
        (OrderStatus.IN_TRIP, OrderEvent.PAYMENT_CONFIRMED),
    ]:
        with pytest.raises(StatePolicyError):
            transition(state, event)


def test_approved_termination_still_needs_bill_and_payment():
    assert transition(OrderStatus.IN_TRIP, OrderEvent.APPROVED_TERMINATION) == OrderStatus.WAIT_PAYMENT
    assert not any(state in {OrderStatus.COMPLETED, OrderStatus.CANCELLED} for state, _ in TRANSITIONS)


def test_version_conflict():
    require_version(2, 2)
    with pytest.raises(StatePolicyError):
        require_version(2, 1)


def test_digest_is_stable_and_includes_target():
    a = {"order_id": "1", "command": {"expected_version": 1, "offer_id": None}}
    b = {"command": {"offer_id": None, "expected_version": 1}, "order_id": "1"}
    assert payload_digest(a) == payload_digest(b)
    b["order_id"] = "2"
    assert payload_digest(a) != payload_digest(b)


def test_replay_decisions():
    scope = IdempotencyScope("7", "order.accept", "click-001")
    digest = payload_digest({"order_id": "1", "expected_version": 1})
    assert replay_decision(scope, digest, None) == ReplayDecision.EXECUTE
    record = ReplayRecord(scope, digest, DedupStatus.PROCESSING)
    assert replay_decision(scope, digest, record) == ReplayDecision.IN_PROGRESS
    record = ReplayRecord(scope, digest, DedupStatus.COMPLETED)
    assert replay_decision(scope, digest, record) == ReplayDecision.REPLAY
    assert replay_decision(scope, "different", record) == ReplayDecision.CONFLICT
    with pytest.raises(ValueError):
        replay_decision(IdempotencyScope("8", "order.accept", "click-001"), digest, record)


@pytest.mark.parametrize("key", ["", " ", "x" * 101, "请求键"])
def test_key_fits_database_contract(key):
    with pytest.raises((ValidationError, ValueError)):
        IdempotencyScope("7", "order.accept", key)
