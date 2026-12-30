"""D08 real HTTP/provider ledger, authorization, independent reversal and recovery."""

from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import test_d04_trip as d04
import test_d05_payment as d05
import test_d07_promotions as d07
from sqlalchemy import delete, func, select

from app.db.session import SessionLocal
from app.integrations.payment.adapter import Scenario
from app.modules.admin.models import AuditEvent, ServiceTicket, TicketEvent
from app.modules.order import refund, termination
from app.modules.order.models import (
    OutboxEvent,
    PaymentRecord,
    RefundRecord,
    RequestDedup,
    RideOrder,
    SettlementEntry,
    TripSample,
)

actors, clock, channel, frozen = d05.actors, d05.clock, d05.channel, d05.frozen
campaign = d07.campaign
client, API = d05.client, d05.API


@pytest.fixture
def cleanup(actors, clock, monkeypatch):
    monkeypatch.setattr(termination, "utcnow", lambda: clock[0])
    monkeypatch.setattr(refund, "utcnow", lambda: clock[0])
    yield
    with SessionLocal.begin() as db:
        db.execute(delete(RefundRecord))
        db.execute(delete(TicketEvent))
        db.execute(delete(ServiceTicket))
        db.execute(delete(AuditEvent).where(AuditEvent.object_type.in_(("REFUND", "SERVICE_TICKET"))))
        db.execute(
            delete(RequestDedup).where(RequestDedup.action.in_(("refund.initiate", "ticket.terminate")))
        )


def ticket(actors, order, kind="COMPLAINT"):
    response = client.post(
        API + "/tickets",
        headers=actors["PASSENGER"],
        json={"order_id": order["id"], "ticket_type": kind, "content": "核实实际行程并处理"},
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def decide(actors, ticket, *, decision="RESOLVED", key=None):
    return client.post(
        API + f"/admin/tickets/{ticket['id']}/resolve",
        headers=actors["ADMIN"] | {"Idempotency-Key": key or uuid4().hex},
        json={"decision": decision, "expected_status": ticket["status"], "reason": "核实并同意处理"},
    )


def approved(actors, order):
    created = ticket(actors, order)
    response = decide(actors, created)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def request_refund(actors, payment, ticket, *, amount="3.00", key=None, role="ADMIN", **changes):
    return client.post(
        API + "/admin/refunds",
        headers=actors[role] | {"Idempotency-Key": key or uuid4().hex},
        json={
            "payment_id": payment["id"],
            "ticket_id": ticket["id"],
            "amount": amount,
            "reason": "工单核实退款",
            **changes,
        },
    )


def read(actors, row, role="ADMIN"):
    return client.get(API + f"/admin/refunds/{row['id']}", headers=actors[role])


def paid(actors, order):
    response = d05.pay(actors, order)
    assert response.status_code == 201, response.text
    return response.json()["data"]


def key_for(row):
    with SessionLocal() as db:
        return db.get(RefundRecord, int(row["id"])).request_key


def assert_reversal(order, amount, count=1):
    with SessionLocal() as db:
        entries = list(db.scalars(select(SettlementEntry).filter_by(order_id=int(order["id"]))))
        assert sum(e.entry_type == "INCOME" for e in entries) == 1
        reversals = [e for e in entries if e.entry_type == "REFUND"]
        assert len(reversals) == count
        assert sum((e.amount for e in reversals), Decimal(0)) == -Decimal(amount)
        assert db.get(RideOrder, int(order["id"])).status == "COMPLETED"


def test_success_replay_new_key_same_ticket_and_originals_preserved(frozen, actors, channel, cleanup):
    payment = paid(actors, frozen)
    approval = approved(actors, frozen)
    with SessionLocal() as db:
        before_bill = db.get(RideOrder, int(frozen["id"])).fare_detail_json
        income_id = db.scalar(select(SettlementEntry.id))
    response = request_refund(actors, payment, approval, key="D08.once")
    assert response.status_code == 201, response.text
    row = response.json()["data"]
    assert row["status"] == "CONFIRMED" and row["confirmed_at"] and row["provider_ref"]
    assert row["amount"] == "3.00" and row["ticket_id"] == approval["id"]
    assert request_refund(actors, payment, approval, key="D08.once").json()["data"] == row
    assert request_refund(actors, payment, approval).json()["data"] == row
    assert read(actors, row).json()["data"] == row
    assert_reversal(frozen, "3.00")
    with SessionLocal() as db:
        assert db.get(PaymentRecord, int(payment["id"])).status == "SUCCEEDED"
        assert db.get(SettlementEntry, income_id).amount == Decimal(payment["amount"])
        assert db.get(RideOrder, int(frozen["id"])).fare_detail_json == before_bill
        assert db.scalar(select(func.count(RefundRecord.id))) == 1
        assert (
            db.scalar(
                select(func.count(OutboxEvent.id)).filter_by(event_key=f"refund:{row['id']}:CONFIRMED")
            )
            == 1
        )
        assert (
            db.scalar(
                select(func.count(AuditEvent.id)).filter_by(object_type="REFUND", action="CONFIRM")
            )
            == 1
        )


@pytest.mark.parametrize("scenario", [Scenario.PENDING, Scenario.UNKNOWN, Scenario.TIMEOUT])
def test_unknown_reserves_balance_and_recovers_by_original_key(
    frozen, actors, channel, cleanup, scenario
):
    payment = paid(actors, frozen)
    approval = approved(actors, frozen)
    channel.refund_scenario = scenario
    response = request_refund(actors, payment, approval, key="D08.unknown", amount="6.00")
    assert response.status_code == 201, response.text
    row = response.json()["data"]
    assert row["status"] in ("PENDING", "UNKNOWN") and row["confirmed_at"] is None
    assert_reversal(frozen, "0", 0)
    second = approved(actors, frozen)
    exceeded = request_refund(actors, payment, second)
    assert exceeded.status_code == 409 and exceeded.json()["error"]["code"] == "REFUND_LIMIT_EXCEEDED"
    channel.settle_refund(key_for(row), succeeded=True)
    with SessionLocal() as db:
        outcomes = refund.reconcile_pending(db, channel)
    assert outcomes == [{"refund_id": row["id"], "status": "CONFIRMED"}]
    assert (
        request_refund(actors, payment, approval, key="D08.unknown", amount="6.00").json()["data"] == row
    )
    assert read(actors, row).json()["data"]["status"] == "CONFIRMED"
    assert_reversal(frozen, "6.00")


def test_failed_refund_retains_history_and_frees_balance(frozen, actors, channel, cleanup):
    payment = paid(actors, frozen)
    channel.refund_scenario = Scenario.FAILURE
    first = request_refund(actors, payment, approved(actors, frozen), amount="8.00")
    assert first.status_code == 201, first.text
    assert first.json()["data"]["status"] == "FAILED"
    assert_reversal(frozen, "0", 0)
    channel.refund_scenario = Scenario.SUCCESS
    second = request_refund(actors, payment, approved(actors, frozen), amount="8.00")
    assert second.status_code == 201 and second.json()["data"]["status"] == "CONFIRMED"
    assert_reversal(frozen, "8.00")
    assert read(actors, first.json()["data"]).json()["data"]["status"] == "FAILED"
    assert request_refund(actors, payment, approved(actors, frozen), amount="0.01").status_code == 409


@pytest.mark.parametrize(
    "field", ["provider", "request_key", "original_trade_no", "amount", "provider_ref"]
)
def test_mismatched_provider_results_never_reverse(frozen, actors, channel, cleanup, monkeypatch, field):
    payment = paid(actors, frozen)
    approval = approved(actors, frozen)
    original = channel.refund

    def bad(*args):
        result = original(*args)
        return result.model_copy(
            update={field: None if field == "provider_ref" else "9.00" if field == "amount" else "wrong"}
        )

    monkeypatch.setattr(channel, "refund", bad)
    response = request_refund(actors, payment, approval)
    assert response.status_code == 409 and response.json()["error"]["code"] == "REFUND_MISMATCH"
    assert_reversal(frozen, "0", 0)
    monkeypatch.setattr(channel, "refund", original)
    with SessionLocal() as db:
        outcomes = refund.reconcile_pending(db, channel)
    assert outcomes[0]["status"] == "CONFIRMED"
    assert_reversal(frozen, "3.00")


def test_channel_success_local_commit_failure_recovered_without_new_refund(
    frozen, actors, channel, cleanup, monkeypatch
):
    payment = paid(actors, frozen)
    approval = approved(actors, frozen)
    original = refund.apply_result

    def fail(*args, **kwargs):
        raise RuntimeError("simulated local failure after channel response")

    monkeypatch.setattr(refund, "apply_result", fail)
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app, raise_server_exceptions=False) as other:
        response = other.post(
            API + "/admin/refunds",
            headers=actors["ADMIN"] | {"Idempotency-Key": "D08.crash"},
            json={
                "payment_id": payment["id"],
                "ticket_id": approval["id"],
                "amount": "3.00",
                "reason": "工单核实退款",
            },
        )
    assert response.status_code == 500
    assert_reversal(frozen, "0", 0)
    monkeypatch.setattr(refund, "apply_result", original)
    response = request_refund(actors, payment, approval, key="D08.crash")
    assert response.status_code == 201 and response.json()["data"]["status"] == "CONFIRMED"
    assert_reversal(frozen, "3.00")


def test_authorization_approval_amount_and_key_conflicts(frozen, actors, channel, cleanup):
    payment = paid(actors, frozen)
    pending = ticket(actors, frozen)
    assert request_refund(actors, payment, pending).json()["error"]["code"] == "REFUND_NOT_APPROVED"
    rejected = decide(actors, pending, decision="REJECTED").json()["data"]
    assert request_refund(actors, payment, rejected).status_code == 409
    approval = approved(actors, frozen)
    for role in ("PASSENGER", "DRIVER", "OTHER"):
        assert request_refund(actors, payment, approval, role=role).status_code == 403
    for amount in ("0.00", "-1.00", "1.001", "9.00"):
        assert request_refund(actors, payment, approval, amount=amount).status_code in (409, 422)
    assert (
        request_refund(actors, payment, approval, payment_id="18446744073709551616").status_code == 404
    )
    row = request_refund(actors, payment, approval, key="D08.key").json()["data"]
    assert request_refund(actors, payment, approval, key="D08.key", amount="2.00").status_code == 409
    assert request_refund(actors, payment, approval, amount="2.00").status_code == 409
    assert request_refund(actors, payment, approved(actors, frozen), key="D08.key").status_code == 409
    assert read(actors, row, "PASSENGER").status_code == 403
    assert client.get(API + "/admin/refunds/999999", headers=actors["ADMIN"]).status_code == 404
    assert client.get(API + f"/admin/refunds/{row['id']}").status_code == 401


def test_unavailable_provider_is_unknown_and_worker_recovers(frozen, actors, channel, cleanup):
    from app.main import app
    from app.modules.order.router import available_payment_port

    payment = paid(actors, frozen)
    approval = approved(actors, frozen)
    app.dependency_overrides[available_payment_port] = lambda: None
    try:
        row = request_refund(actors, payment, approval).json()["data"]
        assert row["status"] == "UNKNOWN" and row["last_error"] == "PROVIDER_UNAVAILABLE"
    finally:
        app.dependency_overrides[available_payment_port] = lambda: channel
    assert read(actors, row).json()["data"]["status"] == "CONFIRMED"
    assert_reversal(frozen, "3.00")


def test_termination_freezes_actual_bill_ticket_audit_and_releases_driver(
    actors, clock, channel, cleanup
):
    order = d04.started(actors)
    created = ticket(actors, order, "TERMINATE")
    d04.sample(actors, order, clock, 0, distance="0")
    clock[0] += timedelta(seconds=15)
    d04.sample(actors, order, clock, 1, distance="100")
    response = decide(actors, created, key="D08.terminate")
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["status"] == "RESOLVED" and result["result"] == "核实并同意处理"
    assert decide(actors, created, key="D08.terminate").json()["data"] == result
    assert decide(actors, created).status_code == 409
    detail = client.get(API + "/orders/" + order["id"], headers=actors["PASSENGER"]).json()["data"]
    assert detail["status"] == "WAIT_PAYMENT" and detail["billing_status"] == "FROZEN"
    assert detail["actual_distance_m"] == 100 and detail["actual_duration_s"] == 15
    assert detail["actual_fare"] == "8.00"
    assert detail["status_history"][-1]["event"] == "APPROVED_TERMINATION"
    assert d04.step(actors, order, "end").status_code == 409
    payment = paid(actors, detail)
    refunded = request_refund(actors, payment, result, amount="8.00")
    assert refunded.status_code == 201, refunded.text
    assert_reversal(order, "8.00")
    with SessionLocal() as db:
        from app.modules.driver.models import DriverProfile

        assert db.get(DriverProfile, actors["ids"][2]).busy_order_id is None
        assert db.scalar(select(func.count(TripSample.id))) == 2
        assert db.scalar(select(func.count(TicketEvent.id)).filter_by(event_type="RESOLVED")) == 1


def test_termination_missing_observations_retains_ticket_then_retries(actors, clock, channel, cleanup):
    order = d04.started(actors)
    created = ticket(actors, order, "TERMINATE")
    response = decide(actors, created, key="D08.review")
    assert response.status_code == 409 and response.json()["error"]["code"] == "BILLING_REVIEW_REQUIRED"
    detail = client.get(API + "/orders/" + order["id"], headers=actors["PASSENGER"]).json()["data"]
    assert detail["status"] == "IN_TRIP" and detail["actual_fare"] is None
    assert detail["billing_status"] == "REVIEW_REQUIRED"
    with SessionLocal() as db:
        assert db.get(ServiceTicket, int(created["id"])).status == "OPEN"
        assert db.scalar(select(func.count(SettlementEntry.id))) == 0
    d04.sample(actors, order, clock, 0, distance="0")
    clock[0] += timedelta(seconds=15)
    d04.sample(actors, order, clock, 1, distance="100")
    assert decide(actors, created, key="D08.review").status_code == 200


def test_provider_io_has_no_open_business_transaction(frozen, actors, channel, cleanup, monkeypatch):
    from app.modules.auth.service import resolve
    from app.modules.order.schemas import RefundRequest

    payment = paid(actors, frozen)
    approval = approved(actors, frozen)
    with SessionLocal() as db:
        principal = resolve(db, actors["ADMIN"]["Authorization"].split()[1])
        original_query, original_refund = channel.query_refund, channel.refund

        def query(*args):
            assert not db.in_transaction()
            return original_query(*args)

        def submit(*args):
            assert not db.in_transaction()
            return original_refund(*args)

        monkeypatch.setattr(channel, "query_refund", query)
        monkeypatch.setattr(channel, "refund", submit)
        result = refund.initiate(
            db,
            principal,
            RefundRequest(
                ticket_id=approval["id"], payment_id=payment["id"], amount="3.00", reason="无锁渠道调用"
            ),
            "D08.io",
            channel,
        )
        assert result.status == "CONFIRMED"


def test_local_commit_failure_rolls_back_reversal_then_recovers(frozen, actors, channel, cleanup):
    from fastapi.testclient import TestClient
    from sqlalchemy import event
    from sqlalchemy.orm import Session

    from app.main import app

    payment = paid(actors, frozen)
    approval = approved(actors, frozen)

    def fail_commit(db):
        if any(
            isinstance(row, RefundRecord) and row.status == "CONFIRMED"
            for row in db.identity_map.values()
        ):
            raise RuntimeError("simulated reversal commit failure")

    event.listen(Session, "before_commit", fail_commit)
    try:
        with TestClient(app, raise_server_exceptions=False) as failing:
            response = failing.post(
                API + "/admin/refunds",
                headers=actors["ADMIN"] | {"Idempotency-Key": "D08.commit"},
                json={
                    "ticket_id": approval["id"],
                    "payment_id": payment["id"],
                    "amount": "3.00",
                    "reason": "工单核实退款",
                },
            )
        assert response.status_code == 500
    finally:
        event.remove(Session, "before_commit", fail_commit)
    assert_reversal(frozen, "0", 0)
    result = request_refund(actors, payment, approval, key="D08.commit")
    assert result.status_code == 201 and result.json()["data"]["status"] == "CONFIRMED"
    assert_reversal(frozen, "3.00")


def test_old_pending_or_failure_result_cannot_downgrade_confirmed(frozen, actors, channel, cleanup):
    payment = paid(actors, frozen)
    row = request_refund(actors, payment, approved(actors, frozen)).json()["data"]
    confirmed = channel.query_refund(key_for(row))
    for status in ("PENDING", "UNKNOWN", "FAILED", "CONFIRMED"):
        with SessionLocal() as db:
            assert (
                refund.apply_result(
                    db, int(row["id"]), confirmed.model_copy(update={"status": status})
                ).status
                == "CONFIRMED"
            )
    assert_reversal(frozen, "3.00")


def test_cross_order_ticket_and_unpaid_payment_are_rejected(frozen, actors, channel, cleanup):
    import test_d03_orders as d03

    payment = paid(actors, frozen)
    other = d03.create(actors).json()["data"]
    wrong = approved(actors, other)
    response = request_refund(actors, payment, wrong)
    assert response.status_code == 409 and response.json()["error"]["code"] == "REFUND_NOT_APPROVED"
    with SessionLocal.begin() as db:
        db.get(PaymentRecord, int(payment["id"])).status = "UNKNOWN"
    assert request_refund(actors, payment, approved(actors, frozen)).status_code == 409
    assert_reversal(frozen, "0", 0)


def test_production_blocks_test_channel_before_refund(frozen, actors, channel, cleanup, monkeypatch):
    from app.core.config import settings

    payment = paid(actors, frozen)
    approval = approved(actors, frozen)
    monkeypatch.setattr(settings, "app_env", "production")
    response = request_refund(actors, payment, approval)
    assert response.status_code == 503
    with SessionLocal() as db:
        assert db.scalar(select(func.count(RefundRecord.id))) == 0


@pytest.mark.parametrize("below_threshold", [False, True])
def test_termination_reconciles_promotion_and_refund_preserves_counts(
    actors, clock, campaign, channel, cleanup, below_threshold
):
    import test_d03_orders as d03

    from app.modules.admin.models import PricingRuleVersion, PromotionVersion, VehicleType
    from app.modules.order.models import PromotionHold

    # Quote qualifies at the full route distance; the terminated trip travels only 100m.
    with SessionLocal.begin() as db:
        kind = db.scalar(select(VehicleType).filter_by(code="DEMO"))
        rule = db.scalar(select(PricingRuleVersion).filter_by(vehicle_type_id=kind.id, version_no=1))
        rule_id, previous = rule.id, rule.base_distance_km
        rule.base_distance_km = Decimal(0)
        if below_threshold:
            db.get(PromotionVersion, campaign[1]).min_fare = Decimal("8.50")
    try:
        quote = d07.offer(actors, campaign).json()["data"]
        response = d03.create(actors, quote_id=quote["quote_id"])
        assert response.status_code == 201, response.text
        order = response.json()["data"]
    finally:
        with SessionLocal.begin() as db:
            db.get(PricingRuleVersion, rule_id).base_distance_km = previous
    order = d03.command(actors, order, "accept").json()["data"]
    for action in ("arrive", "start"):
        order = d04.step(actors, order, action).json()["data"]
    created = ticket(actors, order, "TERMINATE")
    d04.sample(actors, order, clock, 0, distance="0")
    clock[0] += timedelta(seconds=15)
    d04.sample(actors, order, clock, 1, distance="100")
    response = decide(actors, created, key="D08.promotion.terminate")
    assert response.status_code == 200, response.text
    resolved = response.json()["data"]
    detail = client.get(API + "/orders/" + order["id"], headers=actors["PASSENGER"]).json()["data"]
    assert detail["actual_fare"] == ("8.18" if below_threshold else "3.18")
    reserved = int(not below_threshold)
    assert d07.counters(campaign, actors) == (reserved, 0, reserved, 0)
    payment = paid(actors, detail)
    expected_counts = (0, reserved, 0, reserved)
    assert d07.counters(campaign, actors) == expected_counts
    response = request_refund(actors, payment, resolved, amount="3.00")
    assert response.status_code == 201, response.text
    assert response.json()["data"]["status"] == "CONFIRMED"
    assert_reversal(order, "3.00")
    assert d07.counters(campaign, actors) == expected_counts
    with SessionLocal() as db:
        hold = db.scalar(select(PromotionHold).filter_by(order_id=int(order["id"])))
        assert hold.status == ("RELEASED" if below_threshold else "CONSUMED")
        if below_threshold:
            assert hold.released_reason == "BELOW_THRESHOLD"
