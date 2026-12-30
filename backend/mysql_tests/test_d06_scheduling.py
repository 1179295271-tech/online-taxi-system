"""Real MySQL 8.4 locks and unique pending slots under competing workers."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from test_d03_concurrency import created, principal, quoted, run_race

from app.core.http import BusinessError
from app.modules.driver.models import DriverLocation, DriverProfile
from app.modules.order import schedule, service
from app.modules.order.models import DispatchOffer, OrderStatusLog, OutboxEvent, RideOrder
from app.modules.order.quote import create_quote
from app.modules.order.schemas import (
    AcceptOrderRequest,
    CancelOrderRequest,
    CreateOrderRequest,
    QuoteRequest,
    RejectOfferRequest,
)


@pytest.fixture
def isolated(environment):
    factory, ids = environment
    with factory.begin() as db:
        driver = db.scalar(select(DriverProfile).filter_by(account_id=ids["DRIVER"][49][0]))
        driver.busy_order_id = driver.pending_offer_id = None
        driver.online = True
        driver_id = driver.id
    yield environment, driver_id
    with factory.begin() as db:
        db.execute(
            update(DriverProfile)
            .where(DriverProfile.id == driver_id)
            .values(busy_order_id=None, pending_offer_id=None)
        )
        db.execute(
            update(DispatchOffer)
            .where(
                DispatchOffer.order_id.in_(
                    select(RideOrder.id).where(
                        RideOrder.passenger_id.in_([ids["PASSENGER"][index][0] for index in (20, 21)])
                    )
                ),
                DispatchOffer.status == "PENDING",
            )
            .values(status="CANCELLED")
        )
        db.execute(
            update(RideOrder)
            .where(
                RideOrder.passenger_id.in_([ids["PASSENGER"][index][0] for index in (20, 21)]),
                RideOrder.status.not_in(("CANCELLED", "COMPLETED")),
            )
            .values(status="CANCELLED")
        )


def ready(environment, driver_id, now):
    factory, _ = environment
    with factory.begin() as db:
        row = db.get(DriverLocation, driver_id)
        if row is None:
            row = DriverLocation(
                driver_id=driver_id,
                longitude="117.1",
                latitude="39.1",
                coord_system="GCJ02",
                source="SIMULATED",
            )
            db.add(row)
        row.collected_at = row.received_at = now


def offer(environment, order, driver_id, now):
    factory, _ = environment

    def invoke():
        with factory() as db:
            try:
                return schedule.propose(db, int(order.id), driver_id, now)
            except (IntegrityError, OperationalError):
                db.rollback()
                return False

    return invoke


def test_fifty_workers_one_trigger_and_one_offer(isolated):
    environment, driver_id = isolated
    factory, _ = environment
    order = created(environment, 20)
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0) + timedelta(seconds=1)
    with factory.begin() as db:
        row = db.get(RideOrder, int(order.id))
        row.order_type, row.status = "RESERVATION", "SCHEDULED"
        row.appointment_at, row.dispatch_at = now + timedelta(minutes=15), now
        row.accept_deadline = now + timedelta(minutes=25)
        row.estimated_end_at = now + timedelta(minutes=30)

    def scan():
        with factory() as db:
            return schedule.scan(db, clock=lambda: now, dispatch=False)

    outcomes = run_race([scan] * 50)
    assert sum(item["event"] == "TRIGGER" for result in outcomes for item in result) == 1
    ready(environment, driver_id, now)
    assert (
        sum(result is True for result in run_race([offer(environment, order, driver_id, now)] * 50)) == 1
    )
    with factory() as db:
        row = db.get(RideOrder, int(order.id))
        assert row.status == "OFFERED" and row.version == 3
        assert db.scalar(select(func.count(DispatchOffer.id)).filter_by(order_id=row.id)) == 1
        assert db.scalar(select(func.count(OrderStatusLog.id)).filter_by(order_id=row.id)) == 3
        assert db.scalar(select(func.count(OutboxEvent.id)).filter_by(aggregate_id=row.id)) == 3


def test_one_driver_two_orders_one_pending_slot(isolated):
    environment, driver_id = isolated
    factory, _ = environment
    orders = [created(environment, index) for index in (20, 21)]
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0) + timedelta(seconds=1)
    ready(environment, driver_id, now)
    results = run_race([offer(environment, order, driver_id, now) for order in orders])
    assert sum(result is True for result in results) == 1
    with factory() as db:
        pending = db.scalars(
            select(DispatchOffer).where(
                DispatchOffer.driver_id == driver_id, DispatchOffer.status == "PENDING"
            )
        ).all()
        assert len(pending) == 1
        assert db.get(DriverProfile, driver_id).pending_offer_id == pending[0].id


@pytest.mark.parametrize("opponent", ["accept", "reject", "cancel"])
def test_timeout_races_http_command_without_double_transition(isolated, monkeypatch, opponent):
    environment, driver_id = isolated
    factory, ids = environment
    order = created(environment, 20)
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0) + timedelta(seconds=1)
    ready(environment, driver_id, now)
    assert offer(environment, order, driver_id, now)()
    with factory() as db:
        pending = db.scalar(select(DispatchOffer).filter_by(order_id=int(order.id), status="PENDING"))
        offer_id = str(pending.id)
        deadline = pending.deadline
    monkeypatch.setattr(service, "utcnow", lambda: deadline)
    monkeypatch.setattr(schedule, "utcnow", lambda: deadline)

    def timeout():
        with factory() as db:
            return schedule.timed_transition(db, int(order.id), deadline)

    def command():
        with factory() as db:
            if opponent == "accept":
                return service.accept(
                    db,
                    principal(db, ids["DRIVER"][49]),
                    order.id,
                    AcceptOrderRequest(expected_version=2, offer_id=offer_id),
                    uuid4().hex,
                )
            if opponent == "reject":
                return schedule.reject(
                    db,
                    principal(db, ids["DRIVER"][49]),
                    offer_id,
                    RejectOfferRequest(reason="test"),
                    uuid4().hex,
                )
            return service.cancel(
                db,
                principal(db, ids["PASSENGER"][20]),
                order.id,
                CancelOrderRequest(expected_version=2, reason="test"),
                uuid4().hex,
            )

    run_race([timeout, command])
    with factory() as db:
        row = db.get(RideOrder, int(order.id))
        assert row.status in ("DISPATCHING", "CANCELLED") and row.version == 3
        assert db.get(DispatchOffer, int(offer_id)).status in ("TIMEOUT", "CANCELLED")
        assert db.get(DriverProfile, driver_id).pending_offer_id is None
        assert db.scalar(select(func.count(OrderStatusLog.id)).filter_by(order_id=row.id)) == 3


def test_parallel_overlapping_reservations_one_creation_and_millisecond_quote(isolated, monkeypatch):
    environment, _ = isolated
    factory, ids = environment
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    at = (now + timedelta(hours=1)).replace(microsecond=123456, tzinfo=UTC)
    monkeypatch.setattr(service, "utcnow", lambda: now)
    request = quoted(environment, 20)
    with factory() as db:
        from app.modules.intelligent.models import RouteQuote

        snapshot = db.get(RouteQuote, int(request.quote_id))
        places = snapshot.locations_json
    with factory() as db:
        quote = create_quote(
            db,
            ids["PASSENGER"][20][0],
            QuoteRequest(
                origin=places["origin"],
                destination=places["destination"],
                vehicle_type_id=str(ids["kind"]),
                departure_at=at,
            ),
        )
    body = CreateOrderRequest(quote_id=quote.quote_id, type="RESERVATION", appointment_at=at)

    def create():
        with factory() as db:
            return service.create(db, principal(db, ids["PASSENGER"][20]), body, uuid4().hex)

    results = run_race([create] * 10)
    assert sum(not isinstance(result, BusinessError) for result in results) == 1
