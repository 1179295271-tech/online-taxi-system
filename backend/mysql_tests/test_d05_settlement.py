"""D05 MySQL 8.4 real channel, payment contention and unique settlement."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import sqlalchemy as sa
import test_d03_concurrency as d03
import test_d04_billing as d04

from app.core.http import BusinessError
from app.integrations.payment.adapter import Scenario
from app.integrations.payment.adapter import TestPaymentAdapter as Adapter
from app.modules.admin.models import Promotion, PromotionVersion
from app.modules.order import payment
from app.modules.order.models import (
    OrderStatusLog,
    OutboxEvent,
    PaymentRecord,
    PromotionHold,
    PromotionQuota,
    RideOrder,
    SettlementEntry,
)
from app.modules.order.schemas import CreatePaymentRequest


def frozen(environment, monkeypatch, passenger):
    order, clock = d04.running(environment, monkeypatch, passenger)
    d04.record(environment, order, clock, 0, "0")()
    clock[0] += timedelta(seconds=15)
    d04.record(environment, order, clock, 1, "100")()
    return d04.finish(environment, order)()


def pay(environment, order, passenger, port, key=None):
    factory, ids = environment

    def invoke():
        with factory() as db:
            return payment.initiate(
                db,
                d03.principal(db, ids["PASSENGER"][passenger]),
                order.id,
                CreatePaymentRequest(channel="TEST"),
                key or uuid4().hex,
                port,
            )

    return invoke


def counts(environment, order):
    factory, _ = environment
    with factory() as db:
        return (
            db.scalar(sa.select(sa.func.count(PaymentRecord.id)).filter_by(order_id=int(order.id))),
            db.scalar(sa.select(sa.func.count(SettlementEntry.id)).filter_by(order_id=int(order.id))),
            db.scalar(sa.select(sa.func.count(OrderStatusLog.id)).filter_by(order_id=int(order.id))),
            db.get(RideOrder, int(order.id)).status,
        )


def test_fifty_same_http_key_one_payment_and_identical_result(environment, tmp_path, monkeypatch):
    order = frozen(environment, monkeypatch, 10)
    port = Adapter(tmp_path / "same-key.db")
    results = d03.run_race([pay(environment, order, 10, port, "D05.same-http-key")] * 50)
    assert all(not isinstance(result, BusinessError) for result in results)
    assert all(result == results[0] for result in results)
    assert results[0].status == "SUCCEEDED"
    assert counts(environment, order) == (1, 1, 6, "COMPLETED")


def test_fifty_different_keys_share_one_unknown_and_do_not_double_charge(
    environment, tmp_path, monkeypatch
):
    order = frozen(environment, monkeypatch, 11)
    port = Adapter(tmp_path / "unknown.db", payment=Scenario.UNKNOWN)
    results = d03.run_race([pay(environment, order, 11, port) for _ in range(50)])
    assert all(not isinstance(result, BusinessError) for result in results)
    assert len({result.id for result in results}) == 1
    assert counts(environment, order) == (1, 0, 5, "WAIT_PAYMENT")
    factory, _ = environment
    with factory() as db:
        key = db.get(PaymentRecord, int(results[0].id)).request_key
    port.settle_payment(key, succeeded=True)
    notice_body, headers = port.make_notification(key)

    def confirm():
        result = port.verify_notification(notice_body, headers)
        with factory() as db:
            return payment.notification(db, "TEST", result)

    settled = d03.run_race([confirm] * 50)
    assert all(not isinstance(result, BusinessError) for result in settled)
    assert all(result.status == "SUCCEEDED" for result in settled)
    assert counts(environment, order) == (1, 1, 6, "COMPLETED")
    with factory() as db:
        assert (
            db.scalar(
                sa.select(sa.func.count(OutboxEvent.id)).where(
                    OutboxEvent.event_key == f"payment:{results[0].id}:SUCCEEDED"
                )
            )
            == 1
        )


def test_provider_success_local_rollback_then_concurrent_recovery(environment, tmp_path, monkeypatch):
    order = frozen(environment, monkeypatch, 12)
    port = Adapter(tmp_path / "recover.db")
    original = payment.emit

    def fail(*args):
        original(*args)
        raise RuntimeError("mysql local rollback after external success")

    monkeypatch.setattr(payment, "emit", fail)
    try:
        pay(environment, order, 12, port, "D05.recover")()
        raise AssertionError("Expected injected rollback")
    except RuntimeError:
        pass
    assert counts(environment, order) == (1, 0, 5, "WAIT_PAYMENT")
    factory, _ = environment
    with factory() as db:
        row = db.scalar(sa.select(PaymentRecord).filter_by(order_id=int(order.id)))
        payment_id, key = row.id, row.request_key
    assert port.query(key, None).status == "SUCCEEDED"
    monkeypatch.setattr(payment, "emit", original)

    def recover():
        with factory() as db:
            return payment.reconcile(db, payment_id, port)

    results = d03.run_race([recover] * 20)
    assert all(not isinstance(result, BusinessError) for result in results)
    assert all(result.status == "SUCCEEDED" for result in results)
    assert counts(environment, order) == (1, 1, 6, "COMPLETED")


def test_zero_bill_once_without_channel(environment, monkeypatch):
    order = frozen(environment, monkeypatch, 13)
    factory, _ = environment
    with factory.begin() as db:
        row = db.get(RideOrder, int(order.id))
        row.actual_fare = Decimal(0)
        row.fare_detail_json = {
            "base": "0.00",
            "distance": "0.00",
            "duration": "0.00",
            "discount": "0.00",
            "rounding_adjustment": "0.00",
            "total": "0.00",
        }
    results = d03.run_race([pay(environment, order, 13, None) for _ in range(20)])
    assert all(not isinstance(result, BusinessError) for result in results)
    assert all(result.provider == "INTERNAL" and result.amount == "0.00" for result in results)
    assert counts(environment, order) == (1, 1, 6, "COMPLETED")


def test_fifty_success_notifications_consume_quota_once(environment, tmp_path, monkeypatch):
    order = frozen(environment, monkeypatch, 14)
    factory, _ = environment
    with factory.begin() as db:
        row = db.get(RideOrder, int(order.id))
        activity = Promotion(
            code="D05MYSQL", name="D05 concurrent quota", total_quota=2, reserved_count=1, used_count=0
        )
        db.add(activity)
        db.flush()
        version = PromotionVersion(
            promotion_id=activity.id,
            version_no=1,
            min_fare=Decimal(0),
            discount_amount=Decimal(5),
            per_user_limit=1,
            valid_from=row.created_at - timedelta(days=1),
            valid_until=row.created_at + timedelta(days=1),
        )
        db.add(version)
        db.flush()
        row.promotion_version_id = version.id
        row.actual_fare = Decimal("3.00")
        row.fare_detail_json = row.fare_detail_json | {"discount": "5.00", "total": "3.00"}
        db.add(
            PromotionQuota(
                promotion_id=activity.id, account_id=row.passenger_id, reserved_count=1, used_count=0
            )
        )
        db.add(
            PromotionHold(
                order_id=row.id,
                promotion_version_id=version.id,
                account_id=row.passenger_id,
                status="RESERVED",
                changed_at=row.created_at,
            )
        )
        promotion_id, passenger_id = activity.id, row.passenger_id
    port = Adapter(tmp_path / "quota.db", payment=Scenario.PENDING)
    pending = pay(environment, order, 14, port)()
    with factory() as db:
        key = db.get(PaymentRecord, int(pending.id)).request_key
    port.settle_payment(key, succeeded=True)
    body, headers = port.make_notification(key)

    def confirm():
        result = port.verify_notification(body, headers)
        with factory() as db:
            return payment.notification(db, "TEST", result)

    results = d03.run_race([confirm] * 50)
    assert all(not isinstance(result, BusinessError) for result in results)
    assert all(result.status == "SUCCEEDED" for result in results)
    assert counts(environment, order) == (1, 1, 6, "COMPLETED")
    with factory() as db:
        activity = db.get(Promotion, promotion_id)
        quota = db.get(PromotionQuota, (promotion_id, passenger_id))
        assert (activity.reserved_count, activity.used_count) == (0, 1)
        assert (quota.reserved_count, quota.used_count) == (0, 1)
        assert db.scalar(sa.select(PromotionHold).filter_by(order_id=int(order.id))).status == "CONSUMED"
