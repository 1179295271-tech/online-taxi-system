"""MySQL 8.4 D04 atomic freeze, concurrent replay and observation serialization."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import sqlalchemy as sa
import test_d03_concurrency as d03

from app.core.http import BusinessError
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverProfile, Vehicle
from app.modules.order import observation, trip
from app.modules.order.models import OrderStatusLog, OutboxEvent, RideOrder, TripSample
from app.modules.order.observation import trip_observations
from app.modules.order.schemas import OrderCommand, PositionDTO


def running(environment, monkeypatch, passenger):
    factory, ids = environment
    order = d03.created(environment, passenger)
    order = d03.accepting(environment, order)()
    current = [datetime.now(UTC).replace(tzinfo=None, microsecond=0) + timedelta(seconds=2)]
    monkeypatch.setattr(trip, "utcnow", lambda: current[0])
    monkeypatch.setattr(observation, "utcnow", lambda: current[0])
    from app.modules.order.schemas import StartOrderRequest

    for operation in (trip.arrive, trip.start):
        with factory() as db:
            order = operation(
                db,
                d03.principal(db, ids["DRIVER"][0]),
                order.id,
                StartOrderRequest(
                    expected_version=order.version,
                    boarding_code=db.get(RideOrder, int(order.id)).boarding_code,
                )
                if operation is trip.start
                else OrderCommand(expected_version=order.version),
                uuid4().hex,
            )
    return order, current


def record(environment, order, current, seq, meters):
    factory, ids = environment

    def invoke():
        with factory() as db:
            for account_id in sorted(
                (db.get(RideOrder, int(order.id)).passenger_id, ids["DRIVER"][0][0])
            ):
                trip.lock(db, UserAccount, account_id)
            driver = db.scalar(
                sa.select(DriverProfile).filter_by(account_id=ids["DRIVER"][0][0]).with_for_update()
            )
            trip.lock(db, Vehicle, driver.active_vehicle_id)
            trip.lock(db, RideOrder, int(order.id))
            result = trip_observations.record(
                db,
                order.id,
                str(driver.id),
                seq,
                PositionDTO(
                    longitude=117.1,
                    latitude=39.1,
                    coord_system="GCJ02",
                    source="SIMULATED",
                    collected_at=current[0].replace(tzinfo=UTC),
                    received_at=current[0].replace(tzinfo=UTC),
                ),
                trusted_cumulative_m=Decimal(meters),
            )
            db.commit()
            return result

    return invoke


def finish(environment, order, key=None):
    factory, ids = environment

    def invoke():
        with factory() as db:
            return trip.end(
                db,
                d03.principal(db, ids["DRIVER"][0]),
                order.id,
                OrderCommand(expected_version=order.version),
                key or uuid4().hex,
            )

    return invoke


def test_fifty_end_retries_one_frozen_bill_and_one_event(environment, monkeypatch):
    order, clock = running(environment, monkeypatch, 6)
    record(environment, order, clock, 0, "0")()
    clock[0] += timedelta(seconds=15)
    record(environment, order, clock, 1, "100")()
    results = d03.run_race([finish(environment, order, "D04.end.same-key")] * 50)
    assert all(not isinstance(result, BusinessError) for result in results)
    assert all(result == results[0] for result in results)
    assert results[0].billing_status == "FROZEN" and results[0].actual_fare == "8.00"
    factory, ids = environment
    with factory() as db:
        row = db.get(RideOrder, int(order.id))
        assert row.version == 5 and row.status == "WAIT_PAYMENT"
        driver = db.scalar(sa.select(DriverProfile).filter_by(account_id=ids["DRIVER"][0][0]))
        assert driver.busy_order_id is None
        assert db.scalar(sa.select(sa.func.count(OrderStatusLog.id)).filter_by(order_id=row.id)) == 5
        assert db.scalar(sa.select(sa.func.count(OutboxEvent.id)).filter_by(aggregate_id=row.id)) == 5


def test_different_end_keys_only_one_can_freeze(environment, monkeypatch):
    order, clock = running(environment, monkeypatch, 7)
    record(environment, order, clock, 0, "0")()
    clock[0] += timedelta(seconds=15)
    record(environment, order, clock, 1, "100")()
    results = d03.run_race([finish(environment, order) for _ in range(10)])
    assert sum(not isinstance(result, BusinessError) for result in results) == 1
    assert all(result.status == 409 for result in results if isinstance(result, BusinessError))


def test_duplicate_observations_and_end_race_remain_consistent(environment, monkeypatch):
    order, clock = running(environment, monkeypatch, 8)
    records = d03.run_race([record(environment, order, clock, 0, "0")] * 10)
    assert all(not isinstance(result, BusinessError) for result in records)
    assert sum(not result.replayed for result in records) == 1
    clock[0] += timedelta(seconds=15)
    outcomes = d03.run_race([record(environment, order, clock, 1, "100"), finish(environment, order)])
    factory, _ids = environment
    with factory() as db:
        row = db.get(RideOrder, int(order.id))
        samples = db.scalars(
            sa.select(TripSample).filter_by(order_id=row.id).order_by(TripSample.seq_no)
        ).all()
        if row.status == "WAIT_PAYMENT":
            assert row.actual_distance_m == samples[-1].cumulative_m
            assert row.actual_fare == Decimal("8.00")
        else:
            assert row.billing_status == "REVIEW_REQUIRED" and row.actual_fare is None
    if isinstance(outcomes[0], BusinessError):
        assert outcomes[0].code == "STATE_CONFLICT"
