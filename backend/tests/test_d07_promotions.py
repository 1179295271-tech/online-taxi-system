"""BR-14 through the quote, booking, trip and trusted payment entry points."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import test_d03_orders as d03
import test_d04_trip as d04
import test_d05_payment as d05
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from test_d02_quote import request_body

from app.db.session import SessionLocal
from app.integrations.payment.adapter import Scenario
from app.main import app
from app.modules.admin.models import PricingRuleVersion, Promotion, PromotionVersion, VehicleType
from app.modules.intelligent.models import RouteQuote
from app.modules.order import schedule, service
from app.modules.order.models import PromotionHold, PromotionQuota, RideOrder

actors = d03.actors
clock = d04.clock
channel = d05.channel


@pytest.fixture
def campaign(actors):
    now = datetime.now(UTC).replace(tzinfo=None)
    with SessionLocal.begin() as db:
        activity = Promotion(code="D07", name="D07 sample", total_quota=2)
        db.add(activity)
        db.flush()
        version = PromotionVersion(
            promotion_id=activity.id,
            version_no=1,
            min_fare=8,
            discount_amount=5,
            per_user_limit=1,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=1),
        )
        db.add(version)
        db.flush()
        ids = activity.id, version.id
    yield ids
    with SessionLocal.begin() as db:
        db.execute(delete(PromotionHold).filter_by(promotion_version_id=ids[1]))
        db.execute(delete(PromotionQuota).filter_by(promotion_id=ids[0]))
        for table in (RideOrder, RouteQuote):
            db.execute(
                update(table).filter_by(promotion_version_id=ids[1]).values(promotion_version_id=None)
            )
        db.execute(delete(PromotionVersion).filter_by(id=ids[1]))
        db.execute(delete(Promotion).filter_by(id=ids[0]))
        db.execute(delete(VehicleType).filter_by(code="D07-OTHER"))


def offer(actors, campaign, **changes):
    body = request_body() | {"promotion_version_id": str(campaign[1])} | changes
    return d03.client.post(d03.API + "/quotes", headers=actors["PASSENGER"], json=body)


def counters(campaign, actors):
    with SessionLocal() as db:
        activity = db.get(Promotion, campaign[0])
        quota = db.get(PromotionQuota, (activity.id, actors["ids"][0]))
        return (
            activity.reserved_count,
            activity.used_count,
            quota.reserved_count if quota else 0,
            quota.used_count if quota else 0,
        )


def test_booking_replay_and_cancel_release(actors, campaign):
    quote = offer(actors, campaign).json()["data"]
    assert quote["fare"]["total"] == "3.00" and quote["promotion_version_id"] == str(campaign[1])
    assert counters(campaign, actors) == (0, 0, 0, 0)

    def book():
        return d03.create(actors, quote_id=quote["quote_id"], key="D07-book").json()["data"]

    order = book()
    assert book() == order and order["estimated_fare"] == "3.00"
    assert counters(campaign, actors) == (1, 0, 1, 0)
    assert offer(actors, campaign).json()["error"]["code"] == "PROMOTION_UNAVAILABLE"
    for _ in range(2):
        cancelled = d03.command(actors, order, "cancel", reason="取消", key="D07-cancel")
        assert cancelled.json()["data"]["status"] == "CANCELLED"
    assert counters(campaign, actors) == (0, 0, 0, 0)
    with SessionLocal() as db:
        hold = db.scalars(select(PromotionHold).filter_by(order_id=int(order["id"]))).one()
        assert (hold.status, hold.released_reason) == ("RELEASED", "ORDER_CANCELLED")
    assert offer(actors, campaign).status_code == 201


def test_scheduled_quota_released_on_final_deadline_and_reused(actors, campaign):
    now = datetime.now(UTC).replace(microsecond=0)
    with SessionLocal.begin() as db:
        db.get(PromotionVersion, campaign[1]).valid_from = (now + timedelta(hours=1)).replace(
            tzinfo=None
        )

    def reservation(hours):
        when = now + timedelta(hours=hours)
        q = offer(actors, campaign, departure_at=when.isoformat()).json()["data"]
        return {"type": "RESERVATION", "appointment_at": when.isoformat(), "quote_id": q["quote_id"]}

    first, second = reservation(2), reservation(3)

    def book(body):
        return d03.client.post(
            d03.API + "/orders",
            headers=actors["PASSENGER"] | {"Idempotency-Key": body["quote_id"]},
            json=body,
        )

    order = book(first).json()["data"]
    assert order["status"] == "SCHEDULED" and order["estimated_fare"] == "3.00"
    assert book(second).json()["error"]["code"] == "PROMOTION_UNAVAILABLE"
    with SessionLocal() as db:
        ident = int(order["id"])
        departure = (now + timedelta(hours=2)).replace(tzinfo=None)
        assert schedule.timed_transition(db, ident, departure - timedelta(minutes=15)) == "TRIGGER"
        assert counters(campaign, actors) == (1, 0, 1, 0)
        deadline = departure + timedelta(minutes=10)
        assert schedule.timed_transition(db, ident, deadline) == "ACCEPT_DEADLINE"
        assert schedule.timed_transition(db, ident, deadline) is None
        assert (
            db.scalar(select(PromotionHold).filter_by(order_id=ident)).released_reason
            == "ACCEPT_DEADLINE"
        )
    assert counters(campaign, actors) == (0, 0, 0, 0)
    assert book(second).status_code == 201
    assert counters(campaign, actors) == (1, 0, 1, 0)


def test_failed_create_and_cancel_rollback_with_original_key(actors, campaign, monkeypatch):
    quote = offer(actors, campaign).json()["data"]
    headers = actors["PASSENGER"] | {"Idempotency-Key": "D07-retry"}
    body = {"quote_id": quote["quote_id"], "type": "IMMEDIATE"}

    def fail(*args):
        raise RuntimeError("simulated event failure")

    with TestClient(app, raise_server_exceptions=False) as client:
        with monkeypatch.context() as patch:
            patch.setattr(service, "emit", fail)
            assert client.post(d03.API + "/orders", headers=headers, json=body).status_code == 500
        assert counters(campaign, actors) == (0, 0, 0, 0)
        order = client.post(d03.API + "/orders", headers=headers, json=body).json()["data"]
        path = d03.API + f"/orders/{order['id']}/cancel"
        cancel = {"reason": "取消", "expected_version": order["version"]}
        with monkeypatch.context() as patch:
            patch.setattr(service, "emit", fail)
            assert client.post(path, headers=headers, json=cancel).status_code == 500
        assert counters(campaign, actors) == (1, 0, 1, 0)
        assert client.post(path, headers=headers, json=cancel).json()["data"]["status"] == "CANCELLED"
        assert counters(campaign, actors) == (0, 0, 0, 0)


@pytest.mark.parametrize(
    "change", ["disabled", "quota", "expired", "threshold", "future", "vehicle", "user"]
)
def test_changed_offer_rejected_without_partial_order(actors, campaign, change):
    quote = offer(actors, campaign).json()["data"]
    with SessionLocal.begin() as db:
        activity, version = db.get(Promotion, campaign[0]), db.get(PromotionVersion, campaign[1])
        if change == "disabled":
            activity.enabled = False
        elif change == "quota":
            activity.total_quota = 0
        elif change == "expired":
            version.valid_until = datetime.now(UTC).replace(tzinfo=None)
        elif change == "threshold":
            version.min_fare = 9
        elif change == "future":
            version.valid_from = datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1)
        elif change == "vehicle":
            kind = VehicleType(code="D07-OTHER", name="其他车型")
            db.add(kind)
            db.flush()
            version.vehicle_type_id = kind.id
        else:
            activity.used_count = 1
            db.add(PromotionQuota(promotion_id=activity.id, account_id=actors["ids"][0], used_count=1))
    assert offer(actors, campaign).json()["error"]["code"] == "PROMOTION_UNAVAILABLE"
    denied = d03.create(actors, quote_id=quote["quote_id"])
    assert denied.status_code == 409 and denied.json()["error"]["code"] == "PROMOTION_UNAVAILABLE"
    with SessionLocal() as db:
        assert db.scalar(select(RideOrder.id).filter_by(quote_id=int(quote["quote_id"]))) is None
        assert db.scalar(select(PromotionHold.id).filter_by(promotion_version_id=campaign[1])) is None


@pytest.mark.parametrize("mode", ["eligible", "below", "zero"])
def test_end_and_payment_reconcile_locked_discount(actors, clock, campaign, channel, mode):
    # Raise the estimated distance charge above the base fare; actual travel stays at the base.
    with SessionLocal.begin() as db:
        kind = db.scalar(select(VehicleType).filter_by(code="DEMO"))
        rule = db.scalar(select(PricingRuleVersion).filter_by(vehicle_type_id=kind.id, version_no=1))
        rule_id, previous = rule.id, rule.base_distance_km
        rule.base_distance_km = Decimal(0)
        version = db.get(PromotionVersion, campaign[1])
        if mode == "below":
            version.min_fare = Decimal("8.01")
        if mode == "zero":
            version.discount_amount = 200
    try:
        q = offer(actors, campaign).json()["data"]
        order = d03.create(actors, quote_id=q["quote_id"]).json()["data"]
    finally:
        with SessionLocal.begin() as db:
            db.get(PricingRuleVersion, rule_id).base_distance_km = previous
    with SessionLocal.begin() as db:
        db.get(Promotion, campaign[0]).enabled = False
    order = d03.command(actors, order, "accept").json()["data"]
    for action in ("arrive", "start"):
        order = d04.step(actors, order, action).json()["data"]
    d04.sample(actors, order, clock, 0, distance="0")
    clock[0] += timedelta(seconds=15)
    d04.sample(actors, order, clock, 1, distance="0")
    ended = d04.step(actors, order, "end", key="D07-end").json()["data"]
    assert d04.step(actors, order, "end", key="D07-end").json()["data"] == ended
    assert ended["actual_fare"] == {"eligible": "3.00", "below": "8.00", "zero": "0.00"}[mode]
    reserved = int(mode != "below")
    assert counters(campaign, actors) == (reserved, 0, reserved, 0)
    if mode != "zero":
        channel.payment_scenario = Scenario.FAILURE
        assert d05.pay(actors, ended).json()["data"]["status"] == "FAILED"
        assert counters(campaign, actors) == (reserved, 0, reserved, 0)
        channel.payment_scenario = Scenario.SUCCESS
    paid = d05.pay(actors, ended).json()["data"]
    assert paid["status"] == "SUCCEEDED" and paid["amount"] == ended["actual_fare"]
    if mode != "zero":
        for _ in range(2):
            assert d05.notice(channel, paid).status_code == 200
    else:
        assert d05.pay(actors, ended).json()["data"]["id"] == paid["id"]
    assert counters(campaign, actors) == (0, reserved, 0, reserved)
    d05.assert_paid(actors, ended, paid)
    with SessionLocal() as db:
        hold = db.scalar(select(PromotionHold).filter_by(order_id=int(order["id"])))
        assert hold.status == ("RELEASED" if mode == "below" else "CONSUMED")
        if mode == "below":
            assert hold.released_reason == "BELOW_THRESHOLD"
