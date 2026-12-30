"""D06 HTTP contracts and repeatable worker transitions with a controlled UTC clock."""

from datetime import UTC, datetime, timedelta, timezone
from uuid import uuid4

import pytest
import test_d03_orders as d03
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.admin.models import PricingRuleVersion, VehicleType
from app.modules.auth.models import UserAccount
from app.modules.driver import service as drivers
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.order import schedule, service
from app.modules.order.models import DispatchOffer, OrderStatusLog, OutboxEvent, RequestDedup, RideOrder

actors = d03.actors
client, API = d03.client, d03.API


@pytest.fixture
def clock(monkeypatch):
    moments = [datetime.now(UTC).replace(tzinfo=None, microsecond=0)]
    for module in (schedule, service, drivers):
        monkeypatch.setattr(module, "utcnow", lambda: moments[0])
    return moments


@pytest.fixture
def dispatch_actors(actors, clock):
    identity = actors["ids"][2]
    with SessionLocal.begin() as db:
        previous = db.get(DriverLocation, identity)
        values = (
            None
            if previous is None
            else {
                name: getattr(previous, name)
                for name in (
                    "driver_id",
                    "longitude",
                    "latitude",
                    "coord_system",
                    "collected_at",
                    "received_at",
                    "source",
                )
            }
        )
        if previous:
            db.delete(previous)
            db.flush()
        db.add(
            DriverLocation(
                driver_id=identity,
                longitude="117.1",
                latitude="39.1",
                coord_system="GCJ02",
                collected_at=clock[0],
                received_at=clock[0],
                source="SIMULATED",
            )
        )
    yield actors
    with SessionLocal.begin() as db:
        db.execute(delete(RequestDedup).where(RequestDedup.action == "offer.reject"))
        db.execute(delete(DriverLocation).where(DriverLocation.driver_id == identity))
        if values:
            db.add(DriverLocation(**values))


def reservation(actors, at, *, key=None, quote_at=None):
    q = d03.quote(actors, departure=(quote_at or at).isoformat())
    return client.post(
        API + "/orders",
        headers=actors["PASSENGER"] | {"Idempotency-Key": key or uuid4().hex},
        json={"quote_id": q["quote_id"], "type": "RESERVATION", "appointment_at": at.isoformat()},
    )


def run(clock, *, dispatch=True):
    with SessionLocal() as db:
        return schedule.scan(db, clock=lambda: clock[0], dispatch=dispatch)


def detail(actors, order):
    return client.get(API + "/orders/" + order["id"], headers=actors["PASSENGER"]).json()["data"]


def reject(actors, offer_id, *, role="DRIVER", key=None, reason="暂不方便"):
    return client.post(
        API + f"/offers/{offer_id}/reject",
        headers=actors[role] | {"Idempotency-Key": key or uuid4().hex},
        json={"reason": reason},
    )


@pytest.mark.parametrize(
    "offset,expected",
    [
        (timedelta(minutes=30), 201),
        (timedelta(days=7), 201),
        (timedelta(minutes=30, microseconds=-1), 422),
        (timedelta(days=7, microseconds=1), 422),
    ],
)
def test_reservation_boundaries(actors, clock, offset, expected):
    at = (clock[0].replace(tzinfo=UTC) + offset).astimezone(timezone(timedelta(hours=8)))
    response = reservation(actors, at)
    assert response.status_code == expected, response.text
    if expected == 201:
        order = response.json()["data"]
        assert order["status"] == "SCHEDULED"
        assert datetime.fromisoformat(order["dispatch_at"]) == at - timedelta(minutes=15)
        assert datetime.fromisoformat(order["accept_deadline"]) == at + timedelta(minutes=10)


def test_appointment_must_match_quote_and_have_timezone(actors, clock):
    at = clock[0].replace(tzinfo=UTC) + timedelta(hours=1)
    response = reservation(actors, at, quote_at=at + timedelta(minutes=1))
    assert response.status_code == 409 and response.json()["error"]["code"] == "QUOTE_CHANGED"
    response = reservation(actors, at.replace(tzinfo=None), quote_at=at)
    assert response.status_code == 422


def test_passenger_intervals_buffer_and_nonoverlap(actors, clock):
    at = clock[0].replace(tzinfo=UTC) + timedelta(hours=1)
    first = reservation(actors, at).json()["data"]
    end = datetime.fromisoformat(first["estimated_end_at"])
    assert reservation(actors, end + timedelta(minutes=20, seconds=-1)).status_code == 409
    assert reservation(actors, end + timedelta(minutes=20)).status_code == 201
    assert d03.create(actors).status_code == 201


def test_reservation_trigger_is_once_and_cancelled_never_triggers(actors, clock):
    at = clock[0].replace(tzinfo=UTC) + timedelta(hours=1)
    order = reservation(actors, at).json()["data"]
    clock[0] = at.replace(tzinfo=None) - timedelta(minutes=15, microseconds=1)
    assert run(clock, dispatch=False) == []
    clock[0] += timedelta(microseconds=1)
    assert run(clock, dispatch=False) == [{"order_id": order["id"], "event": "TRIGGER"}]
    assert run(clock, dispatch=False) == []
    current = detail(actors, order)
    assert current["version"] == 2 and current["status"] == "DISPATCHING"
    assert d03.command(actors, current, "cancel", reason="不出发").status_code == 200
    assert run(clock) == []
    with SessionLocal() as db:
        assert db.scalar(select(func.count(OutboxEvent.id))) == 3


def test_scheduled_cancel_before_trigger_and_create_replay(actors, clock):
    at = clock[0].replace(tzinfo=UTC) + timedelta(hours=1)
    q = d03.quote(actors, departure=at.isoformat())
    body = {"quote_id": q["quote_id"], "type": "RESERVATION", "appointment_at": at.isoformat()}
    headers = actors["PASSENGER"] | {"Idempotency-Key": uuid4().hex}
    response = client.post(API + "/orders", headers=headers, json=body)
    assert response.status_code == 201
    order = response.json()["data"]
    assert d03.command(actors, order, "cancel", reason="提前取消").status_code == 200
    assert client.post(API + "/orders", headers=headers, json=body).json()["data"] == order
    clock[0] = at.replace(tzinfo=None)
    assert run(clock) == []
    assert [entry["event"] for entry in detail(actors, order)["status_history"]] == ["CREATE", "CANCEL"]


def test_immediate_conflicts_with_nearby_reservation(actors, clock):
    at = clock[0].replace(tzinfo=UTC) + timedelta(minutes=30)
    assert reservation(actors, at).status_code == 201
    clock[0] += timedelta(minutes=11)
    q = d03.quote(actors, departure=clock[0].replace(tzinfo=UTC).isoformat())
    with SessionLocal.begin() as db:
        from app.modules.intelligent.models import RouteQuote

        db.get(RouteQuote, int(q["quote_id"])).expires_at = clock[0] + timedelta(minutes=2)
    response = d03.create(actors, quote_id=q["quote_id"])
    assert response.status_code == 409 and response.json()["error"]["code"] == "RESERVATION_CONFLICT"


def test_reservation_uses_pricing_effective_at_departure(actors, clock):
    with SessionLocal.begin() as db:
        kind = db.scalar(select(VehicleType).filter_by(code="DEMO"))
        current = db.scalar(
            select(PricingRuleVersion)
            .filter_by(vehicle_type_id=kind.id)
            .order_by(PricingRuleVersion.version_no.desc())
        )
        original_expiry = current.expires_at
        rule_id = current.id
        effective = clock[0] + timedelta(minutes=45)
        current.expires_at = effective
        future = PricingRuleVersion(
            vehicle_type_id=kind.id,
            version_no=current.version_no + 1,
            base_fare="18.00",
            base_distance_km=current.base_distance_km,
            base_duration_min=current.base_duration_min,
            price_per_km=current.price_per_km,
            price_per_min=current.price_per_min,
            effective_at=effective,
        )
        db.add(future)
        db.flush()
        future_id = future.id
    try:
        at = clock[0].replace(tzinfo=UTC) + timedelta(hours=1)
        response = reservation(actors, at)
        assert response.status_code == 201, response.text
        order = response.json()["data"]
        assert order["pricing_rule_id"] == str(future_id) and order["estimated_fare"] == "18.00"
        assert d03.command(actors, order, "cancel", reason="规则验证").status_code == 200
    finally:
        with SessionLocal.begin() as db:
            # Remove this test's snapshots before its temporary pricing rule.
            from app.modules.intelligent.models import RouteQuote

            db.execute(delete(OutboxEvent))
            db.execute(delete(OrderStatusLog))
            db.execute(delete(RideOrder))
            db.execute(delete(RouteQuote))
            db.execute(delete(PricingRuleVersion).where(PricingRuleVersion.id == future_id))
            db.get(PricingRuleVersion, rule_id).expires_at = original_expiry


def test_offer_visible_owned_reject_replay_and_exclusion(dispatch_actors, clock):
    actors = dispatch_actors
    order = d03.create(actors).json()["data"]
    assert run(clock) == [{"order_id": order["id"], "event": "OFFER"}]
    assert run(clock) == []
    profile = client.get(API + "/drivers/me", headers=actors["DRIVER"]).json()["data"]
    offer = profile["pending_offer"]
    assert offer["order_id"] == order["id"] and offer["expected_version"] == 2
    assert datetime.fromisoformat(offer["deadline"]).replace(tzinfo=None) == clock[0] + timedelta(
        seconds=30
    )
    assert reject(actors, offer["id"], role="PASSENGER").status_code == 403
    assert reject(actors, "18446744073709551616").status_code == 404
    offline = client.post(API + "/drivers/me/online", headers=actors["DRIVER"], json={"online": False})
    assert offline.status_code == 409
    key = uuid4().hex
    response = reject(actors, offer["id"], key=key)
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["status"] == "DISPATCHING" and result["version"] == 3
    assert reject(actors, offer["id"], key=key).json()["data"] == result
    assert reject(actors, offer["id"], key=key, reason="改变内容").status_code == 409
    assert reject(actors, offer["id"]).status_code == 409
    assert run(clock) == []
    assert d03.command(actors, result, "accept").status_code == 409
    with SessionLocal() as db:
        row = db.get(DispatchOffer, int(offer["id"]))
        assert row.status == "REJECTED" and row.response_reason == "暂不方便"
        assert db.get(DriverProfile, actors["ids"][2]).pending_offer_id is None


@pytest.mark.parametrize("action", ["accept", "cancel", "timeout", "final", "late_reject"])
def test_offer_terminal_actions_release_slot(dispatch_actors, clock, action):
    actors = dispatch_actors
    order = d03.create(actors).json()["data"]
    run(clock)
    order = detail(actors, order)
    with SessionLocal() as db:
        offer_id = str(db.scalar(select(DispatchOffer.id)))
    if action == "accept":
        response = d03.command(actors, order, "accept", offer_id=offer_id)
        assert response.status_code == 200, response.text
        status, expected = "ACCEPTED", "ACCEPTED"
    elif action == "cancel":
        assert d03.command(actors, order, "cancel", reason="改计划").status_code == 200
        status, expected = "CANCELLED", "CANCELLED"
    elif action == "late_reject":
        clock[0] += timedelta(seconds=30)
        assert reject(actors, offer_id).status_code == 200
        status, expected = "DISPATCHING", "TIMEOUT"
    else:
        clock[0] += timedelta(seconds=30 if action == "timeout" else 300)
        result = run(clock)
        assert result == [
            {
                "order_id": order["id"],
                "event": "OFFER_TIMEOUT" if action == "timeout" else "ACCEPT_DEADLINE",
            }
        ]
        status, expected = (
            ("DISPATCHING", "TIMEOUT") if action == "timeout" else ("CANCELLED", "CANCELLED")
        )
    assert detail(actors, order)["status"] == status
    assert run(clock) == []
    with SessionLocal() as db:
        assert db.get(DispatchOffer, int(offer_id)).status == expected
        driver = db.get(DriverProfile, actors["ids"][2])
        assert driver.pending_offer_id is None
        assert (driver.busy_order_id is not None) == (action == "accept")
        assert db.scalar(select(func.count(OrderStatusLog.id))) == 3


def test_late_reservation_scan_triggers_then_cancels_once(actors, clock):
    at = clock[0].replace(tzinfo=UTC) + timedelta(hours=1)
    order = reservation(actors, at).json()["data"]
    clock[0] = at.replace(tzinfo=None) + timedelta(minutes=10)
    assert [item["event"] for item in run(clock)] == ["TRIGGER", "ACCEPT_DEADLINE"]
    assert run(clock) == [] and detail(actors, order)["status"] == "CANCELLED"


def test_slow_scan_rechecks_clock_before_issuing_offer(dispatch_actors, clock):
    actors = dispatch_actors
    order = d03.create(actors).json()["data"]
    moments = iter((clock[0], clock[0] + timedelta(minutes=5)))
    with SessionLocal() as db:
        assert schedule.scan(db, clock=lambda: next(moments)) == []
    assert detail(actors, order)["status"] == "DISPATCHING"
    clock[0] += timedelta(minutes=5)
    assert run(clock) == [{"order_id": order["id"], "event": "ACCEPT_DEADLINE"}]


def test_rejection_rematches_another_driver_preserving_history(dispatch_actors, clock):
    actors = dispatch_actors
    order = d03.create(actors).json()["data"]
    run(clock)
    with SessionLocal() as db:
        first_id = str(db.scalar(select(DispatchOffer.id)))
    assert reject(actors, first_id).status_code == 200
    with SessionLocal.begin() as db:
        original = db.get(Vehicle, actors["ids"][3])
        account = UserAccount(
            phone="19806000001",
            role="DRIVER",
            display_name="D06 next",
            password_hash="test-only",
            identity_status="APPROVED",
        )
        db.add(account)
        db.flush()
        driver = DriverProfile(account_id=account.id, qualification_status="APPROVED", online=True)
        db.add(driver)
        db.flush()
        vehicle = Vehicle(
            driver_id=driver.id,
            vehicle_type_id=original.vehicle_type_id,
            plate_no="D06NEXT",
            approval_status="APPROVED",
            enabled=True,
        )
        db.add(vehicle)
        db.flush()
        driver.active_vehicle_id = vehicle.id
        db.add(
            DriverLocation(
                driver_id=driver.id,
                longitude="117.1",
                latitude="39.1",
                coord_system="GCJ02",
                source="SIMULATED",
                collected_at=clock[0],
                received_at=clock[0],
            )
        )
        account_id, driver_id, vehicle_id = account.id, driver.id, vehicle.id
    try:
        assert run(clock) == [{"order_id": order["id"], "event": "OFFER"}]
        assert run(clock) == []
        with SessionLocal() as db:
            offers = list(db.scalars(select(DispatchOffer).order_by(DispatchOffer.id)))
            assert [(o.round_no, o.status) for o in offers] == [(1, "REJECTED"), (2, "PENDING")]
            assert offers[1].driver_id == driver_id
            assert db.get(DriverProfile, driver_id).pending_offer_id == offers[1].id
        current = detail(actors, order)
        assert d03.command(actors, current, "cancel", reason="取消预约").status_code == 200
    finally:
        with SessionLocal.begin() as db:
            db.get(DriverProfile, driver_id).pending_offer_id = None
            db.get(DriverProfile, driver_id).active_vehicle_id = None
            db.flush()
            db.execute(delete(DispatchOffer).where(DispatchOffer.driver_id == driver_id))
            db.execute(delete(DriverLocation).where(DriverLocation.driver_id == driver_id))
            db.execute(delete(Vehicle).where(Vehicle.id == vehicle_id))
            db.execute(delete(DriverProfile).where(DriverProfile.id == driver_id))
            db.execute(delete(UserAccount).where(UserAccount.id == account_id))


@pytest.mark.parametrize("invalid", ["stale", "future", "offline", "production", "received"])
def test_dispatch_requires_eligible_driver_and_fresh_position(
    dispatch_actors, clock, monkeypatch, invalid
):
    actors = dispatch_actors
    order = d03.create(actors).json()["data"]
    with SessionLocal.begin() as db:
        location = db.get(DriverLocation, actors["ids"][2])
        if invalid == "stale":
            location.collected_at -= timedelta(seconds=16)
        elif invalid == "future":
            location.collected_at += timedelta(seconds=1)
        elif invalid == "received":
            location.received_at -= timedelta(seconds=16)
        elif invalid == "offline":
            db.get(DriverProfile, actors["ids"][2]).online = False
        else:
            monkeypatch.setattr(settings, "app_env", "production")
    assert run(clock) == []
    assert detail(actors, order)["status"] == "DISPATCHING"
