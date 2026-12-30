"""D09 proposals race real D03 commands and other workers on disposable MySQL 8.4."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
import test_d03_concurrency as d03
import test_d06_scheduling as d06
from sqlalchemy import func, select

from app.core.http import BusinessError
from app.modules.driver.models import DriverProfile
from app.modules.order.dispatch import DispatchService
from app.modules.order.models import DispatchOffer, OrderStatusLog, OutboxEvent, RideOrder

isolated = d06.isolated


@pytest.mark.parametrize("competitor", ["workers", "accept", "cancel"])
def test_competing_for_single_transition(isolated, competitor):
    environment, driver_id = isolated
    factory, _ = environment
    order = d03.created(environment, 20)
    # Use a distinct observation window from earlier shared-fixture cases.
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0) + timedelta(seconds=25)
    d06.ready(environment, driver_id, now)
    oid = int(order.id)
    with factory.begin() as db:
        db.get(RideOrder, oid).accept_deadline = now + timedelta(seconds=12)
    with factory() as db:
        plan = DispatchService.propose(db, now, limit=1)
        assert [(p.order_id, p.driver_id) for p in plan.result.matches] == [(str(oid), str(driver_id))]
        db.commit()

    def dispatch():
        with factory() as db:
            snapshot = replace(plan, timings=plan.timings.copy())
            return DispatchService.commit(db, snapshot, lambda: now)

    jobs = [dispatch] * 8
    if competitor == "accept":
        jobs.append(d03.accepting(environment, order, driver=49))
    elif competitor == "cancel":
        jobs.append(d03.cancelling(environment, order, passenger=20))
    results = d03.run_race(jobs)
    committed = sum(len(batch) for batch in results[:8])
    human = competitor != "workers" and not isinstance(results[-1], BusinessError)
    assert committed + int(human) == 1
    with factory() as db:
        row = db.get(RideOrder, oid)
        driver = db.get(DriverProfile, driver_id)
        offers = db.scalars(select(DispatchOffer).where(DispatchOffer.order_id == oid)).all()
        assert row.version == order.version + 1
        assert len(offers) == committed
        assert db.scalar(select(func.count(OrderStatusLog.id)).filter_by(order_id=oid)) == 2
        assert db.scalar(select(func.count(OutboxEvent.id)).filter_by(aggregate_id=oid)) == 2
        if committed:
            assert row.status == "OFFERED" and offers[0].status == "PENDING"
            assert driver.pending_offer_id == offers[0].id and driver.busy_order_id is None
            assert offers[0].deadline == row.accept_deadline
        else:
            assert row.status == ("ACCEPTED" if competitor == "accept" else "CANCELLED")
            assert driver.pending_offer_id is None
            assert driver.busy_order_id == (oid if competitor == "accept" else None)
