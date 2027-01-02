"""D90 cross-module invariants using real MySQL locks and the trusted test channel."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import test_d03_concurrency as d03
import test_d04_billing as d04
import test_d05_settlement as d05
import test_d08_recovery as d08
from sqlalchemy import func, select

from app.core.http import BusinessError
from app.integrations.payment.adapter import Scenario
from app.integrations.payment.adapter import TestPaymentAdapter as Adapter
from app.modules.admin.models import Promotion, PromotionVersion
from app.modules.order import payment, schedule, service, trip
from app.modules.order.models import (
    DispatchOffer,
    OrderStatusLog,
    OutboxEvent,
    PaymentRecord,
    PromotionHold,
    PromotionQuota,
    RideOrder,
    SettlementEntry,
)
from app.modules.order.schemas import OrderCommand

admin = d08.admin


def test_cancel_races_due_reservation_trigger_and_never_reopens(environment, monkeypatch):
    factory, accounts = environment
    departure = datetime.now(UTC).replace(microsecond=0) + timedelta(hours=2)
    body = d03.quoted(environment, 22, appointment=departure)
    with factory() as db:
        order = service.create(db, d03.principal(db, accounts["PASSENGER"][22]), body, uuid4().hex)
    due = departure.replace(tzinfo=None) - timedelta(minutes=15)
    monkeypatch.setattr(service, "utcnow", lambda: due)

    def trigger():
        with factory() as db:
            return schedule.timed_transition(db, int(order.id), due)

    results = d03.run_race([trigger] * 20 + [d03.cancelling(environment, order, 22)])
    assert sum(result == "TRIGGER" for result in results[:-1]) <= 1
    with factory() as db:
        current = db.get(RideOrder, int(order.id))
        version, status = current.version, current.status
    if status != "CANCELLED":
        # Cancellation lost only on expected-version conflict; retry on the observed version.
        assert isinstance(results[-1], BusinessError) and results[-1].code == "STATE_CONFLICT"
        updated = order.model_copy(update={"version": version})
        d03.cancelling(environment, updated, 22)()
    with factory() as db:
        row = db.get(RideOrder, int(order.id))
        assert row.status == "CANCELLED"
        assert schedule.timed_transition(db, row.id, due + timedelta(hours=1)) is None
        assert db.scalar(select(func.count(DispatchOffer.id)).filter_by(order_id=row.id)) == 0
        assert db.scalar(select(func.count(OrderStatusLog.id)).filter_by(order_id=row.id)) == row.version
        assert (
            db.scalar(select(func.count(OutboxEvent.id)).filter_by(aggregate_id=row.id)) == row.version
        )


def discounted_frozen(environment, monkeypatch):
    factory, accounts = environment
    now = datetime.now(UTC).replace(tzinfo=None, microsecond=0)
    with factory.begin() as db:
        activity = Promotion(code=uuid4().hex, name="D90 lifecycle", total_quota=1)
        db.add(activity)
        db.flush()
        version = PromotionVersion(
            promotion_id=activity.id,
            version_no=1,
            min_fare=0,
            discount_amount=5,
            per_user_limit=1,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=1),
        )
        db.add(version)
        db.flush()
        activity_id, version_id = activity.id, version.id
    body = d03.quoted(environment, 22, promotion_version_id=str(version_id))
    with factory() as db:
        order = service.create(db, d03.principal(db, accounts["PASSENGER"][22]), body, uuid4().hex)
    order = d03.accepting(environment, order)()
    clock = [datetime.now(UTC).replace(tzinfo=None, microsecond=0) + timedelta(seconds=2)]
    from app.modules.order import observation

    monkeypatch.setattr(trip, "utcnow", lambda: clock[0])
    monkeypatch.setattr(observation, "utcnow", lambda: clock[0])
    from app.modules.order.schemas import StartOrderRequest

    for operation in (trip.arrive, trip.start):
        with factory() as db:
            order = operation(
                db,
                d03.principal(db, accounts["DRIVER"][0]),
                order.id,
                StartOrderRequest(
                    expected_version=order.version,
                    boarding_code=db.get(RideOrder, int(order.id)).boarding_code,
                )
                if operation is trip.start
                else OrderCommand(expected_version=order.version),
                uuid4().hex,
            )
    d04.record(environment, order, clock, 0, "0")()
    clock[0] += timedelta(seconds=15)
    d04.record(environment, order, clock, 1, "100")()
    order = d04.finish(environment, order)()
    assert order.actual_fare == "3.00"
    return order, activity_id


def test_failed_payment_retry_callbacks_and_refund_preserve_ledger_and_quota(
    environment,
    admin,
    tmp_path,
    monkeypatch,
):
    factory, accounts = environment
    order, activity_id = discounted_frozen(environment, monkeypatch)
    port = Adapter(tmp_path / "d90-channel.db", payment=Scenario.FAILURE)
    failed = d05.pay(environment, order, 22, port, "D90.first-failed")()
    assert failed.status == "FAILED"
    with factory() as db:
        hold = db.scalar(select(PromotionHold).filter_by(order_id=int(order.id)))
        assert hold.status == "RESERVED"
        assert db.get(Promotion, activity_id).reserved_count == 1
        assert db.scalar(select(func.count(SettlementEntry.id)).filter_by(order_id=int(order.id))) == 0
    port.payment_scenario = Scenario.PENDING
    pending = d05.pay(environment, order, 22, port, "D90.retry")()
    with factory() as db:
        key = db.get(PaymentRecord, int(pending.id)).request_key
    trusted = port.settle_payment(key, succeeded=True)
    with factory() as db, pytest.raises(BusinessError) as mismatch:
        payment.notification(db, "TEST", trusted.model_copy(update={"amount": "9.00"}))
    assert mismatch.value.code == "PAYMENT_MISMATCH"
    body, headers = port.make_notification(key)

    def confirm():
        result = port.verify_notification(body, headers)
        with factory() as db:
            return payment.notification(db, "TEST", result)

    results = d03.run_race([confirm] * 50)
    assert all(not isinstance(r, BusinessError) and r.status == "SUCCEEDED" for r in results)
    with factory() as db:
        quota = db.get(PromotionQuota, (activity_id, accounts["PASSENGER"][22][0]))
        assert (quota.reserved_count, quota.used_count) == (0, 1)
        assert db.scalar(select(PromotionHold).filter_by(order_id=int(order.id))).status == "CONSUMED"
        assert db.scalar(select(func.count(PaymentRecord.id)).filter_by(order_id=int(order.id))) == 2
        assert db.scalar(select(func.count(SettlementEntry.id)).filter_by(order_id=int(order.id))) == 1
    ticket = d08.approval(environment, admin, order)
    refunds = d03.run_race(
        [d08.initiate(environment, admin, results[0], ticket, port, amount="3.00", key="D90.refund")]
        * 20
    )
    assert all(not isinstance(r, BusinessError) and r.status == "CONFIRMED" for r in refunds)
    with factory() as db:
        entries = db.scalars(select(SettlementEntry).filter_by(order_id=int(order.id))).all()
        assert len(entries) == 2 and sum(row.amount for row in entries) == Decimal(0)
        assert {row.entry_type for row in entries} == {"INCOME", "REFUND"}
        assert db.get(RideOrder, int(order.id)).status == "COMPLETED"
        quota = db.get(PromotionQuota, (activity_id, accounts["PASSENGER"][22][0]))
        assert (quota.reserved_count, quota.used_count) == (0, 1)
        assert db.scalar(select(PromotionHold).filter_by(order_id=int(order.id))).status == "CONSUMED"
