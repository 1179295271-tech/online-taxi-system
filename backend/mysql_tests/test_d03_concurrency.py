"""Run explicitly against a disposable MySQL 8.4 DB: pytest mysql_tests -q.

Uses real concurrent connections and the same command/auth/eligibility services as HTTP.
This directory is intentionally outside the default SQLite test suite.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import pytest
import sqlalchemy as sa

from app.core.http import BusinessError
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.auth.service import Principal
from app.modules.driver.models import DriverProfile
from app.modules.order import service
from app.modules.order.models import (
    OrderStatusLog,
    OutboxEvent,
    RequestDedup,
    RideOrder,
)
from app.modules.order.quote import create_quote
from app.modules.order.schemas import (
    AcceptOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    QuoteRequest,
)


def principal(db, identity):
    return Principal(db.get(UserAccount, identity[0]), db.get(AuthSession, identity[1]))


def quoted(environment, passenger=0, *, promotion_version_id=None, appointment=None):
    factory, ids = environment
    with factory() as db:
        q = create_quote(
            db,
            ids["PASSENGER"][passenger][0],
            QuoteRequest.model_validate(
                {
                    "origin": {
                        "name": "北门",
                        "longitude": 117.1,
                        "latitude": 39.1,
                        "coord_system": "GCJ02",
                    },
                    "destination": {
                        "name": "体育馆",
                        "longitude": 117.108,
                        "latitude": 39.1,
                        "coord_system": "GCJ02",
                    },
                    "vehicle_type_id": str(ids["kind"]),
                    "promotion_version_id": promotion_version_id,
                    "departure_at": appointment or datetime.now(UTC),
                }
            ),
        )
    return CreateOrderRequest(
        quote_id=q.quote_id,
        type="RESERVATION" if appointment else "IMMEDIATE",
        appointment_at=appointment,
    )


def created(environment, passenger=0):
    factory, ids = environment
    body = quoted(environment, passenger)
    with factory() as db:
        return service.create(db, principal(db, ids["PASSENGER"][passenger]), body, uuid4().hex)


def run_race(functions):
    barrier = Barrier(len(functions))

    def invoke(fn):
        barrier.wait(timeout=30)
        try:
            return fn()
        except BusinessError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=len(functions)) as executor:
        return list(executor.map(invoke, functions))


def accepting(environment, order, driver=0, key=None):
    factory, ids = environment

    def invoke():
        with factory() as db:
            return service.accept(
                db,
                principal(db, ids["DRIVER"][driver]),
                order.id,
                AcceptOrderRequest(expected_version=order.version),
                key or uuid4().hex,
            )

    return invoke


def cancelling(environment, order, passenger=0, key=None):
    factory, ids = environment

    def invoke():
        with factory() as db:
            return service.cancel(
                db,
                principal(db, ids["PASSENGER"][passenger]),
                order.id,
                CancelOrderRequest(expected_version=order.version, reason="test"),
                key or uuid4().hex,
            )

    return invoke


def test_a06_concurrent_publishers_get_one_receipt(environment):
    from app.modules.auth.event_transport import NotifyEvent, publish

    factory, _ = environment
    order = created(environment, 23)
    with factory() as db:
        event = db.scalars(sa.select(OutboxEvent).filter_by(aggregate_id=int(order.id))).one()
        notification = NotifyEvent(event_id=str(event.id), event_key=event.event_key, order_id=order.id)

    def notify():
        with factory() as db:
            return publish(db, notification).delivery_id

    assert len(set(run_race([notify] * 8))) == 1


def test_fifty_drivers_one_order_exactly_one_winner(environment):
    order = created(environment)
    results = run_race([accepting(environment, order, i) for i in range(50)])
    winners = [result for result in results if not isinstance(result, BusinessError)]
    assert len(winners) == 1
    assert all(result.status == 409 for result in results if isinstance(result, BusinessError))
    factory, _ = environment
    with factory() as db:
        row = db.get(RideOrder, int(order.id))
        assert row.version == 2 and row.status == "ACCEPTED"
        assert (
            db.scalar(
                sa.select(sa.func.count(DriverProfile.id)).where(DriverProfile.busy_order_id == row.id)
            )
            == 1
        )
        assert (
            db.scalar(
                sa.select(sa.func.count(OrderStatusLog.id)).where(OrderStatusLog.order_id == row.id)
            )
            == 2
        )
        assert (
            db.scalar(sa.select(sa.func.count(OutboxEvent.id)).where(OutboxEvent.aggregate_id == row.id))
            == 2
        )
    cancelling(environment, winners[0])()


def test_one_driver_two_orders_only_one_occupied(environment):
    orders = [created(environment, i) for i in (1, 2)]
    results = run_race([accepting(environment, order) for order in orders])
    assert sum(not isinstance(result, BusinessError) for result in results) == 1
    for index, result in enumerate(results):
        cancelling(
            environment, result if not isinstance(result, BusinessError) else orders[index], index + 1
        )()


def test_cancel_accept_race_only_one_transition_for_expected_version(environment):
    for i in range(10):
        order = created(environment, 3)
        results = run_race([accepting(environment, order), cancelling(environment, order, 3)])
        winners = [result for result in results if not isinstance(result, BusinessError)]
        assert len(winners) == 1
        assert winners[0].version == 2
        factory, _ = environment
        with factory() as db:
            assert (
                db.scalar(
                    sa.select(sa.func.count(OrderStatusLog.id)).where(
                        OrderStatusLog.order_id == int(order.id)
                    )
                )
                == 2
            )
            assert (
                db.scalar(
                    sa.select(sa.func.count(OutboxEvent.id)).where(
                        OutboxEvent.aggregate_id == int(order.id)
                    )
                )
                == 2
            )
        if winners[0].status == "ACCEPTED":
            cancelling(environment, winners[0], 3)()


def test_fifty_same_key_creates_one_result_and_one_event(environment):
    factory, ids = environment
    body, key = quoted(environment, 4), uuid4().hex

    def invoke():
        with factory() as db:
            return service.create(db, principal(db, ids["PASSENGER"][4]), body, key)

    results = run_race([invoke] * 50)
    assert all(not isinstance(result, BusinessError) for result in results)
    assert all(result == results[0] for result in results)
    with factory() as db:
        assert (
            db.scalar(sa.select(sa.func.count(RequestDedup.id)).where(RequestDedup.request_key == key))
            == 1
        )
        assert (
            db.scalar(
                sa.select(sa.func.count(OrderStatusLog.id)).where(
                    OrderStatusLog.order_id == int(results[0].id)
                )
            )
            == 1
        )
    cancelling(environment, results[0], 4)()


def test_case_sensitive_keys_and_digest_conflict(environment):
    order = created(environment, 5)
    accepted = accepting(environment, order, key="D03.Case")()
    # A different key must execute and fail the stale version, never replay.
    with pytest.raises(BusinessError) as different:
        accepting(environment, order, key="d03.case")()
    assert different.value.code == "STATE_CONFLICT"
    factory, ids = environment
    with factory() as db, pytest.raises(BusinessError) as changed:
        service.accept(
            db,
            principal(db, ids["DRIVER"][0]),
            order.id,
            AcceptOrderRequest(expected_version=999),
            "D03.Case",
        )
    assert changed.value.code == "IDEMPOTENCY_CONFLICT"
    cancelling(environment, accepted, 5)()
