"""D05 HTTP and durable payment transaction tests with A05's actual channel ledger."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import test_d04_trip as d04
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.integrations.payment.adapter import Scenario
from app.integrations.payment.adapter import TestPaymentAdapter as Adapter
from app.main import app
from app.modules.admin.models import Promotion, PromotionVersion
from app.modules.auth.service import resolve
from app.modules.order import payment, router
from app.modules.order.models import (
    OrderStatusLog,
    OutboxEvent,
    PaymentRecord,
    PromotionHold,
    PromotionQuota,
    RequestDedup,
    RideOrder,
    SettlementEntry,
)
from app.modules.order.schemas import CreatePaymentRequest, PaymentDTO

actors = d04.actors
clock = d04.clock
client = d04.client
API = d04.API


@pytest.fixture
def channel(tmp_path, monkeypatch, clock):
    monkeypatch.setattr(settings, "test_payment_db", tmp_path / "channel.db")
    monkeypatch.setattr(payment, "utcnow", lambda: clock[0])
    port = Adapter(settings.test_payment_db)
    app.dependency_overrides[router.available_payment_port] = lambda: port
    yield port
    app.dependency_overrides.pop(router.available_payment_port, None)
    with SessionLocal.begin() as db:
        db.execute(delete(SettlementEntry))
        db.execute(delete(PaymentRecord))
        db.execute(delete(RequestDedup).where(RequestDedup.action == "payment.initiate"))


@pytest.fixture
def frozen(actors, clock, channel):
    order = d04.started(actors)
    d04.sample(actors, order, clock, 0, distance="0")
    clock[0] += timedelta(seconds=15)
    d04.sample(actors, order, clock, 1, distance="100")
    response = d04.step(actors, order, "end")
    assert response.status_code == 200, response.text
    order = response.json()["data"]
    assert order["status"] == "WAIT_PAYMENT" and order["billing_status"] == "FROZEN"
    return order


def pay(actors, order, key=None, *, role="PASSENGER", **extra):
    return client.post(
        API + f"/orders/{order['id']}/payments",
        headers=actors[role] | {"Idempotency-Key": key or uuid4().hex},
        json={"channel": "TEST", **extra},
    )


def read(actors, row, role="PASSENGER"):
    return client.get(API + f"/payments/{row['id']}", headers=actors[role])


def payment_key(payment_id):
    with SessionLocal() as db:
        return db.get(PaymentRecord, int(payment_id)).request_key


def notice(port, row):
    raw, headers = port.make_notification(payment_key(row["id"]))
    return client.post(API + "/payment-notifications/TEST", content=raw, headers=headers)


def assert_paid(actors, order, row):
    detail = client.get(API + "/orders/" + order["id"], headers=actors["PASSENGER"])
    assert detail.status_code == 200, detail.text
    detail = detail.json()["data"]
    assert detail["status"] == "COMPLETED" and detail["payment_status"] == "SUCCEEDED"
    assert detail["paid_at"] and detail["review_status"] == "AVAILABLE"
    assert detail["version"] == order["version"] + 1
    with SessionLocal() as db:
        entries = db.scalars(select(SettlementEntry).filter_by(order_id=int(order["id"]))).all()
        assert len(entries) == 1 and entries[0].entry_type == "INCOME"
        assert entries[0].reference_id == int(row["id"])
        assert entries[0].amount == Decimal(row["amount"])
        logs = db.scalars(select(OrderStatusLog).filter_by(order_id=int(order["id"]))).all()
        assert len(logs) == 6 and logs[-1].event_key.endswith("PAYMENT_CONFIRMED")
        event = db.scalar(select(OutboxEvent).filter_by(event_key=f"payment:{row['id']}:SUCCEEDED"))
        assert event.payload_json["version"] == order["version"] + 1
        assert (
            db.scalar(
                select(func.count(OutboxEvent.id)).filter_by(event_key=f"payment:{row['id']}:SUCCEEDED")
            )
            == 1
        )


def test_success_replay_notifications_and_unique_income(frozen, actors, channel):
    response = pay(actors, frozen, key="pay-once")
    assert response.status_code == 201, response.text
    row = PaymentDTO.model_validate(response.json()["data"]).model_dump(mode="json")
    assert row["status"] == "SUCCEEDED" and row["amount"] == "8.00"
    assert row["provider"] == "TEST" and row["confirmed_at"] and row["provider_trade_no"]
    repeated = pay(actors, frozen, key="pay-once")
    assert repeated.status_code == 201 and repeated.json()["data"] == row
    assert repeated.json()["trace_id"] != response.json()["trace_id"]
    assert pay(actors, frozen).json()["data"]["id"] == row["id"]
    assert read(actors, row).json()["data"] == row
    for _ in range(3):
        assert notice(channel, row).status_code == 200
    assert_paid(actors, frozen, row)
    with SessionLocal() as db:
        assert db.scalar(select(func.count(PaymentRecord.id))) == 1


@pytest.mark.parametrize("scenario", [Scenario.PENDING, Scenario.UNKNOWN])
def test_pending_unknown_keep_one_payment_and_query_recovers(frozen, actors, channel, scenario):
    channel.payment_scenario = scenario
    first = pay(actors, frozen, key="uncertain").json()["data"]
    assert first["status"] in ("PROCESSING", "UNKNOWN")
    new_key = pay(actors, frozen, key="new-http-key")
    assert new_key.status_code == 201 and new_key.json()["data"]["id"] == first["id"]
    with SessionLocal() as db:
        assert db.scalar(select(func.count(PaymentRecord.id))) == 1
        assert db.scalar(select(func.count(SettlementEntry.id))) == 0
        assert db.get(RideOrder, int(frozen["id"])).status == "WAIT_PAYMENT"
    channel.settle_payment(payment_key(first["id"]), succeeded=True)
    response = read(actors, first)
    assert response.status_code == 200, response.text
    final = response.json()["data"]
    assert final["status"] == "SUCCEEDED"
    # HTTP idempotency preserves the original response; query is the live snapshot.
    assert pay(actors, frozen, key="uncertain").json()["data"] == first
    assert_paid(actors, frozen, final)


def test_channel_timeout_after_success_is_queryable_without_second_charge(frozen, actors, channel):
    channel.payment_scenario = Scenario.TIMEOUT
    response = pay(actors, frozen, key="timeout")
    assert response.status_code == 201, response.text
    unknown = response.json()["data"]
    assert unknown["status"] == "UNKNOWN" and unknown["confirmed_at"] is None
    original = payment_key(unknown["id"])
    final = read(actors, unknown).json()["data"]
    assert final["status"] == "SUCCEEDED" and payment_key(final["id"]) == original
    assert_paid(actors, frozen, final)


def test_failure_retained_new_operation_can_retry_but_same_key_cannot(frozen, actors, channel):
    channel.payment_scenario = Scenario.FAILURE
    failed = pay(actors, frozen, key="failed").json()["data"]
    assert failed["status"] == "FAILED"
    channel.payment_scenario = Scenario.SUCCESS
    assert pay(actors, frozen, key="failed").json()["data"] == failed
    succeeded = pay(actors, frozen, key="retry").json()["data"]
    assert succeeded["status"] == "SUCCEEDED" and succeeded["id"] != failed["id"]
    assert notice(channel, failed).status_code == 200
    assert_paid(actors, frozen, succeeded)
    with SessionLocal() as db:
        assert db.scalar(select(func.count(PaymentRecord.id))) == 2


@pytest.mark.parametrize(
    "field,value",
    [
        ("amount", "0.01"),
        ("order_no", "OTHER"),
        ("provider", "OTHER"),
        ("provider_trade_no", None),
        ("request_key", "wrong-key"),
    ],
)
def test_mismatched_trusted_provider_result_never_confirms(
    frozen, actors, channel, monkeypatch, field, value
):
    original = channel.initiate

    def incorrect(*args):
        issued = original(*args)
        return issued.model_copy(update={"result": issued.result.model_copy(update={field: value})})

    monkeypatch.setattr(channel, "initiate", incorrect)
    response = pay(actors, frozen, key="mismatch")
    assert response.status_code == 409, response.text
    assert response.json()["error"]["code"] == "PAYMENT_MISMATCH"
    with SessionLocal() as db:
        row = db.scalar(select(PaymentRecord))
        assert row.status == "CREATED" and row.confirmed_at is None
        assert db.scalar(select(func.count(SettlementEntry.id))) == 0
        assert db.get(RideOrder, int(frozen["id"])).status == "WAIT_PAYMENT"
    # The persisted intent is recoverable using the unmodified provider query.
    final = read(actors, {"id": str(row.id)}).json()["data"]
    assert final["status"] == "SUCCEEDED"


def test_notification_rejects_unsigned_tampered_oversized_and_unknown_provider(frozen, actors, channel):
    channel.payment_scenario = Scenario.PENDING
    row = pay(actors, frozen).json()["data"]
    raw, headers = channel.make_notification(payment_key(row["id"]))
    path = API + "/payment-notifications/TEST"
    assert client.post(path, content=raw).status_code == 403
    assert client.post(path, content=raw + b" ", headers=headers).status_code == 403
    assert client.post(path, content=b"x" * 8193, headers=headers).status_code == 413
    assert (
        client.post(API + "/payment-notifications/OTHER", content=raw, headers=headers).status_code
        == 422
    )
    assert client.post(path, content=raw, headers=list(headers.items()) * 2).status_code == 403
    channel.settle_payment(payment_key(row["id"]), succeeded=True)
    assert (
        client.post(path, content=raw, headers=headers).status_code == 200
    )  # Old notice queries authoritative result.
    assert_paid(actors, frozen, read(actors, row).json()["data"])


def test_owner_roles_input_and_unknown_resources(frozen, actors, channel):
    for role in ("DRIVER", "ADMIN"):
        assert pay(actors, frozen, role=role).status_code == 403
    assert pay(actors, frozen, role="OTHER").status_code == 404
    assert pay(actors, frozen, amount="0.01").status_code == 422
    assert pay(actors, frozen, channel="OTHER").status_code == 422
    assert (
        client.post(
            API + f"/orders/{frozen['id']}/payments",
            headers=actors["PASSENGER"],
            json={"channel": "TEST"},
        ).status_code
        == 422
    )
    row = pay(actors, frozen).json()["data"]
    assert read(actors, row, "OTHER").status_code == 404
    for role in ("PASSENGER", "DRIVER", "ADMIN"):
        assert read(actors, row, role).status_code == 200
    assert read(actors, {"id": "18446744073709551616"}).status_code == 404
    assert client.get(API + f"/payments/{row['id']}").status_code == 401
    other = d04.create(actors, owner="OTHER").json()["data"]
    assert pay(actors, frozen, key="target-key").status_code == 201
    response = pay(actors, other, key="target-key")
    assert response.status_code == 409 and response.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_unfrozen_bill_does_not_leave_intent(actors, clock, channel):
    order = d04.started(actors)
    response = pay(actors, order)
    assert response.status_code == 409 and response.json()["error"]["code"] == "BILL_NOT_FROZEN"
    with SessionLocal() as db:
        assert db.scalar(select(func.count(PaymentRecord.id))) == 0
        assert (
            db.scalar(
                select(func.count(RequestDedup.id)).where(RequestDedup.action == "payment.initiate")
            )
            == 0
        )


def test_external_success_local_failure_recovers_original_key(frozen, actors, channel, monkeypatch):
    original = payment.emit

    def fail(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("after provider success before local commit")

    monkeypatch.setattr(payment, "emit", fail)
    with TestClient(app, raise_server_exceptions=False) as failing:
        response = failing.post(
            API + f"/orders/{frozen['id']}/payments",
            headers=actors["PASSENGER"] | {"Idempotency-Key": "recover"},
            json={"channel": "TEST"},
        )
        assert response.status_code == 500
    with SessionLocal() as db:
        row = db.scalar(select(PaymentRecord))
        assert row.status == "CREATED"
        assert db.scalar(select(func.count(SettlementEntry.id))) == 0
        assert db.get(RideOrder, int(frozen["id"])).status == "WAIT_PAYMENT"
        original_key = row.request_key
    assert channel.query(original_key, None).status == "SUCCEEDED"
    monkeypatch.setattr(payment, "emit", original)
    recovered = pay(actors, frozen, key="recover")
    assert recovered.status_code == 201, recovered.text
    assert payment_key(recovered.json()["data"]["id"]) == original_key
    assert_paid(actors, frozen, recovered.json()["data"])


def test_crash_after_intent_before_channel_is_recoverable(frozen, actors, channel):
    with SessionLocal() as db:
        principal = resolve(db, actors["PASSENGER"]["Authorization"].split()[1])
        payment_id, _ = payment.claim(
            db, principal, frozen["id"], CreatePaymentRequest(channel="TEST"), "pre-submit"
        )
    response = read(actors, {"id": str(payment_id)})
    assert response.status_code == 200 and response.json()["data"]["status"] == "SUCCEEDED"
    assert_paid(actors, frozen, response.json()["data"])


def test_channel_io_happens_after_commit(frozen, actors, channel, monkeypatch):
    with SessionLocal() as db:
        principal = resolve(db, actors["PASSENGER"]["Authorization"].split()[1])
        original_query, original_initiate = channel.query, channel.initiate

        def query(*args):
            assert not db.in_transaction()
            return original_query(*args)

        def initiate(*args):
            assert not db.in_transaction()
            return original_initiate(*args)

        monkeypatch.setattr(channel, "query", query)
        monkeypatch.setattr(channel, "initiate", initiate)
        result = payment.initiate(
            db, principal, frozen["id"], CreatePaymentRequest(channel="TEST"), "no-lock-io", channel
        )
        assert result.status == "SUCCEEDED"


def test_zero_bill_has_traceable_internal_payment_and_income(frozen, actors, channel, monkeypatch):
    with SessionLocal.begin() as db:
        order = db.get(RideOrder, int(frozen["id"]))
        order.actual_fare = Decimal(0)
        order.fare_detail_json = {
            "base": "0.00",
            "distance": "0.00",
            "duration": "0.00",
            "discount": "0.00",
            "rounding_adjustment": "0.00",
            "total": "0.00",
        }

    def never(*args):
        raise AssertionError("Zero payment must not call provider")

    monkeypatch.setattr(channel, "query", never)
    monkeypatch.setattr(channel, "initiate", never)
    response = pay(actors, frozen)
    assert response.status_code == 201, response.text
    row = response.json()["data"]
    assert row["provider"] == "INTERNAL" and row["amount"] == "0.00"
    assert row["provider_trade_no"] == f"ZERO-{row['id']}"
    assert_paid(actors, frozen, row)


def test_unavailable_provider_keeps_unknown_and_prod_rejects_test(frozen, actors, channel, monkeypatch):
    app.dependency_overrides[router.available_payment_port] = lambda: None
    response = pay(actors, frozen)
    assert response.status_code == 201 and response.json()["data"]["status"] == "UNKNOWN"
    row = response.json()["data"]
    app.dependency_overrides[router.available_payment_port] = lambda: channel
    assert read(actors, row).json()["data"]["status"] == "SUCCEEDED"
    monkeypatch.setattr(settings, "app_env", "production")
    assert client.post(API + "/payment-notifications/TEST", content=b"{}").status_code == 403


@pytest.fixture
def promotion(frozen, actors, channel, clock):
    """D07's persisted reservation boundary, without pretending its booking API exists."""
    with SessionLocal.begin() as db:
        activity = Promotion(
            code="D05TEST", name="D05 synthetic hold", total_quota=2, reserved_count=1, used_count=0
        )
        db.add(activity)
        db.flush()
        version = PromotionVersion(
            promotion_id=activity.id,
            version_no=1,
            min_fare=Decimal(0),
            discount_amount=Decimal(5),
            per_user_limit=1,
            valid_from=clock[0] - timedelta(days=1),
            valid_until=clock[0] + timedelta(days=1),
        )
        db.add(version)
        db.flush()
        order = db.get(RideOrder, int(frozen["id"]))
        order.promotion_version_id = version.id
        order.actual_fare = Decimal("3.00")
        order.fare_detail_json = order.fare_detail_json | {"discount": "5.00", "total": "3.00"}
        db.add(
            PromotionHold(
                order_id=order.id,
                promotion_version_id=version.id,
                account_id=order.passenger_id,
                status="RESERVED",
                changed_at=clock[0],
            )
        )
        db.add(
            PromotionQuota(
                promotion_id=activity.id, account_id=order.passenger_id, reserved_count=1, used_count=0
            )
        )
        ids = activity.id, version.id, order.passenger_id
    yield ids
    with SessionLocal.begin() as db:
        db.get(RideOrder, int(frozen["id"])).promotion_version_id = None
        db.execute(delete(PromotionHold).where(PromotionHold.order_id == int(frozen["id"])))
        db.execute(delete(PromotionQuota).where(PromotionQuota.promotion_id == ids[0]))
        db.execute(delete(PromotionVersion).where(PromotionVersion.id == ids[1]))
        db.execute(delete(Promotion).where(Promotion.id == ids[0]))


def test_success_consumes_persisted_promotion_once(frozen, actors, channel, promotion):
    channel.payment_scenario = Scenario.PENDING
    response = pay(actors, frozen)
    assert response.status_code == 201, response.text
    row = response.json()["data"]
    assert row["amount"] == "3.00"
    with SessionLocal() as db:
        assert db.get(Promotion, promotion[0]).reserved_count == 1
    channel.settle_payment(payment_key(row["id"]), succeeded=True)
    for _ in range(3):
        assert notice(channel, row).status_code == 200
    assert_paid(actors, frozen, read(actors, row).json()["data"])
    with SessionLocal() as db:
        activity = db.get(Promotion, promotion[0])
        quota = db.get(PromotionQuota, (promotion[0], promotion[2]))
        hold = db.scalar(select(PromotionHold).filter_by(order_id=int(frozen["id"])))
        assert (activity.reserved_count, activity.used_count) == (0, 1)
        assert (quota.reserved_count, quota.used_count) == (0, 1)
        assert hold.status == "CONSUMED"


def test_promotion_failure_stays_reserved_and_bad_hold_prevents_payment(
    frozen, actors, channel, promotion
):
    channel.payment_scenario = Scenario.FAILURE
    assert pay(actors, frozen).json()["data"]["status"] == "FAILED"
    with SessionLocal.begin() as db:
        assert db.get(Promotion, promotion[0]).reserved_count == 1
        db.scalar(select(PromotionHold).filter_by(order_id=int(frozen["id"]))).status = "CONSUMED"
    response = pay(actors, frozen)
    assert response.status_code == 409 and response.json()["error"]["code"] == "PROMOTION_STATE_CONFLICT"
    with SessionLocal() as db:
        assert db.scalar(select(func.count(PaymentRecord.id))) == 1
        assert db.scalar(select(func.count(SettlementEntry.id))) == 0


def test_promotion_settlement_rollback_does_not_consume_quota(
    frozen, actors, channel, promotion, monkeypatch
):
    original = payment.emit

    def fail(*args):
        original(*args)
        raise RuntimeError("injected promotion settlement failure")

    monkeypatch.setattr(payment, "emit", fail)
    with TestClient(app, raise_server_exceptions=False) as failing:
        assert (
            failing.post(
                API + f"/orders/{frozen['id']}/payments",
                headers=actors["PASSENGER"] | {"Idempotency-Key": "promo-recover"},
                json={"channel": "TEST"},
            ).status_code
            == 500
        )
    with SessionLocal() as db:
        activity = db.get(Promotion, promotion[0])
        assert (activity.reserved_count, activity.used_count) == (1, 0)
        assert (
            db.scalar(select(PromotionHold).filter_by(order_id=int(frozen["id"]))).status == "RESERVED"
        )
        assert db.scalar(select(func.count(SettlementEntry.id))) == 0
    monkeypatch.setattr(payment, "emit", original)
    assert pay(actors, frozen, key="promo-recover").json()["data"]["status"] == "SUCCEEDED"
    with SessionLocal() as db:
        assert db.get(Promotion, promotion[0]).used_count == 1


def test_live_nonzero_payments_fail_closed_in_production(frozen, actors, channel, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    response = pay(actors, frozen)
    assert response.status_code == 503 and response.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"
    with SessionLocal() as db:
        assert db.scalar(select(func.count(PaymentRecord.id))) == 0


def test_worker_scan_recovers_original_intent_and_is_repeatable(frozen, actors, channel):
    channel.payment_scenario = Scenario.UNKNOWN
    first = pay(actors, frozen).json()["data"]
    channel.settle_payment(payment_key(first["id"]), succeeded=True)
    with SessionLocal() as db:
        assert payment.reconcile_pending(db, channel, 1) == [
            {"payment_id": first["id"], "status": "SUCCEEDED"}
        ]
        assert payment.reconcile_pending(db, channel, 1) == []
        with pytest.raises(ValueError):
            payment.reconcile_pending(db, channel, 0)
    assert_paid(actors, frozen, read(actors, first).json()["data"])


def test_worker_scan_reports_mismatch_without_corrupting_state(frozen, actors, channel, monkeypatch):
    channel.payment_scenario = Scenario.PENDING
    first = pay(actors, frozen).json()["data"]
    original = channel.query
    monkeypatch.setattr(
        channel, "query", lambda *args: original(*args).model_copy(update={"amount": "0.01"})
    )
    with SessionLocal() as db:
        result = payment.reconcile_pending(db, channel)
        assert result == [{"payment_id": first["id"], "review_code": "PAYMENT_MISMATCH"}]
        assert db.get(RideOrder, int(frozen["id"])).status == "WAIT_PAYMENT"
        assert db.scalar(select(func.count(SettlementEntry.id))) == 0
