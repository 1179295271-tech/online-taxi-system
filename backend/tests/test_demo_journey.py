"""Step demonstration exercises actual order commands, samples, bill and test pay."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete, select
from test_city_dispatch import API, actors, book, call, client, create, fleet  # noqa: F401

from app.core.config import settings
from app.db.session import SessionLocal
from app.integrations.payment.adapter import TestPaymentAdapter as Adapter
from app.main import app
from app.modules.intelligent.models import DemoJourney
from app.modules.order import demo_journey, observation, payment, router, service, trip
from app.modules.order.models import PaymentRecord, RequestDedup, SettlementEntry, TripSample
from app.modules.passenger.models import Review


@pytest.fixture
def demo(fleet, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(settings, "amap_web_service_key", None)
    now = [datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=1)]
    for module in (demo_journey, service, trip, observation, payment):
        monkeypatch.setattr(module, "utcnow", lambda: now[0])
    port = Adapter(tmp_path / "test-channel.db")
    app.dependency_overrides[router.available_payment_port] = lambda: port
    scene = create(fleet)
    call(fleet, "/city/join", {"scenario_id": scene["id"]}, role="DRIVER")
    path, _ = book(fleet, scene)
    scene = call(fleet, path + "/tick")
    driver = next(d for d in scene["drivers"] if d["state"] == "OFFERED")
    order = scene["orders"][0]
    scene = call(
        fleet,
        path + "/respond",
        {
            "driver_id": driver["id"],
            "order_id": order["id"],
            "expected_version": order["version"],
            "action": "ACCEPT",
        },
    )
    yield fleet, now, path, scene["orders"][0]
    app.dependency_overrides.pop(router.available_payment_port, None)
    with SessionLocal.begin() as db:
        db.execute(delete(Review))
        db.execute(delete(SettlementEntry))
        db.execute(delete(PaymentRecord))
        db.execute(delete(TripSample))
        db.execute(delete(DemoJourney))
        db.execute(
            delete(RequestDedup).where(RequestDedup.action.in_(("payment.initiate", "review.submit")))
        )


def state(demo):
    people, _, path, order = demo
    response = client.get(API + path + "/journeys/" + order["id"], headers=people["PASSENGER"])
    assert response.status_code == 200, response.text
    return response.json()["data"]


def step(demo, action, *, key=None, body=None, status=200, role="DRIVER"):
    people, _, path, _ = demo
    data = state(demo)
    body = body or {
        "action": action,
        "order_id": data["order"]["id"],
        "expected_version": data["order"]["version"],
        "expected_revision": data["revision"],
    }
    if action == "START" and "boarding_code" not in body:
        body["boarding_code"] = data["order"]["boarding_code"]
    return call(people, path + "/journey-step", body, key=key, status=status, role=role)


def advance(demo, seconds=5):
    demo[1][0] += timedelta(seconds=seconds)
    with SessionLocal() as db:
        demo_journey.scan(db)


def finish_segment(demo):
    for _ in range(100):
        data = state(demo)
        if not data["moving"]:
            return data
        advance(demo)
    raise AssertionError("Simulator did not finish movement")


def test_step_trip_bill_test_payment_review_and_terminal_privacy(demo):
    people, _now, _path, order = demo
    data = step(demo, "PREPARE")
    assert data["phase"] == "PICKUP" and data["revision"] == 1
    step(demo, "MOVE")
    data = finish_segment(demo)
    assert data["travelled_m"] == pytest.approx(data["total_m"], abs=0.001)
    data = step(demo, "ARRIVE")
    assert data["order"]["status"] == "ARRIVED"
    with SessionLocal() as db:
        assert not db.scalars(select(TripSample).where(TripSample.order_id == int(order["id"]))).all()
    data = step(demo, "START")
    assert data["order"]["status"] == "IN_TRIP" and data["travelled_m"] == 0
    with SessionLocal() as db:
        baseline = db.scalars(select(TripSample).where(TripSample.order_id == int(order["id"]))).one()
        assert baseline.seq_no == 0 and baseline.cumulative_m == 0 and baseline.quality == "VALID"
    # Pause for explanation: wall-time observations continue and do not add distance.
    for _ in range(8):
        advance(demo)
    assert state(demo)["travelled_m"] == 0
    moving = step(demo, "MOVE")
    assert moving["target_m"] == pytest.approx(moving["total_m"])
    # A ride already moving when upgraded must also pass its old stopping point.
    with SessionLocal.begin() as db:
        db.get(DemoJourney, int(order["id"])).target_m = Decimal(str(moving["total_m"])) / 4
    arrived = finish_segment(demo)
    assert arrived["travelled_m"] == pytest.approx(moving["total_m"], abs=0.001)
    data = step(demo, "END")
    ended = data["order"]
    assert ended["status"] == "WAIT_PAYMENT" and ended["billing_status"] == "FROZEN"
    assert ended["actual_distance_m"] == pytest.approx(ended["service_route"]["distance_m"], abs=0.01)
    assert ended["observation_source"] == "SIMULATED" and ended["actual_duration_s"] >= 40
    paid = call(people, "/orders/" + order["id"] + "/payments", {"channel": "TEST"}, status=201)
    assert paid["status"] == "SUCCEEDED"
    review = call(
        people,
        "/orders/" + order["id"] + "/reviews",
        {"score": 5, "content": "分步演示完成"},
        status=201,
    )
    assert review
    assert state(demo)["order"]["status"] == "COMPLETED"
    with SessionLocal() as db:
        assert (
            len(
                db.scalars(
                    select(SettlementEntry).where(SettlementEntry.order_id == int(order["id"]))
                ).all()
            )
            == 1
        )
    guidance = client.get(
        API + "/orders/" + order["id"] + "/guidance", headers=people["PASSENGER"]
    ).json()["data"]
    assert guidance["position"] is None


def test_steps_replay_versions_ownership_and_no_early_finish(demo):
    _people, _, _path, order = demo
    step(demo, "MOVE", status=409)
    step(demo, "PREPARE", role="OTHER", status=404)
    key = uuid4().hex
    body = {
        "action": "PREPARE",
        "order_id": order["id"],
        "expected_version": order["version"],
        "expected_revision": 0,
    }
    first = step(demo, "PREPARE", key=key, body=body)
    again = step(demo, "PREPARE", key=key, body=body)
    assert first["revision"] == again["revision"] == 1
    step(demo, "PREPARE", body=body, status=409)
    changed = dict(body, action="MOVE", expected_revision=1)
    step(demo, "MOVE", key=key, body=changed)  # different action scope
    step(demo, "MOVE", status=409)
    step(demo, "END", status=409)
    step(demo, "PAUSE")
    assert not state(demo)["moving"]
    step(demo, "MOVE")
    finish_segment(demo)
    step(demo, "ARRIVE")
    key = uuid4().hex
    data = state(demo)
    body = {
        "action": "START",
        "order_id": order["id"],
        "expected_version": data["order"]["version"],
        "expected_revision": data["revision"],
    }
    first = step(demo, "START", body=body, key=key)
    again = step(demo, "START", body=body, key=key)
    assert first["revision"] == again["revision"]
    step(demo, "END", status=409)
    with SessionLocal() as db:
        assert (
            len(db.scalars(select(TripSample).where(TripSample.order_id == int(order["id"]))).all()) == 1
        )


def test_pause_resume_and_bill_only_distance_driven(demo):
    step(demo, "PREPARE")
    step(demo, "MOVE")
    finish_segment(demo)
    step(demo, "ARRIVE")
    step(demo, "START")
    step(demo, "MOVE")
    advance(demo, 1)
    step(demo, "END", status=409)
    paused = step(demo, "PAUSE")
    assert not paused["moving"] and paused["order"]["status"] == "IN_TRIP"
    advance(demo, 3)
    assert state(demo)["travelled_m"] == paused["travelled_m"]
    assert state(demo)["order"]["actual_fare"] is None
    step(demo, "MOVE")
    advance(demo, 1)
    stopped = step(demo, "PAUSE")
    assert paused["travelled_m"] < stopped["travelled_m"] < stopped["total_m"]
    body = {
        "action": "END",
        "order_id": stopped["order"]["id"],
        "expected_version": stopped["order"]["version"],
        "expected_revision": stopped["revision"],
    }
    key = uuid4().hex
    bill = step(demo, "END", key=key, body=body)["order"]
    assert bill["status"] == "WAIT_PAYMENT" and bill["billing_status"] == "FROZEN"
    assert bill["actual_distance_m"] == pytest.approx(stopped["travelled_m"])
    result = client.get(API + "/me/latest-dropoff", headers=demo[0]["PASSENGER"]).json()["data"]
    assert result["order_id"] == stopped["order"]["id"]
    for coord in ("longitude", "latitude"):
        assert result["place"][coord] == stopped["travelled_path"][-1][coord]
    assert step(demo, "END", key=key, body=body)["order"] == bill
    step(demo, "MOVE", status=409)


def test_worker_gap_is_reported_and_never_fabricated_as_travel(demo):
    step(demo, "PREPARE")
    step(demo, "MOVE")
    finish_segment(demo)
    step(demo, "ARRIVE")
    step(demo, "START")
    step(demo, "MOVE")
    advance(demo, 40)
    data = state(demo)
    assert data["travelled_m"] == 0 and not data["moving"]
    assert data["order"]["billing_status"] == "REVIEW_REQUIRED"
    assert "OBSERVATION_GAP" in data["order"]["billing_review_reason"]


def test_simulation_is_unavailable_in_production(demo, monkeypatch):
    people, _, path, order = demo
    monkeypatch.setattr(settings, "app_env", "production")
    response = client.get(API + path + "/journeys/" + order["id"], headers=people["PASSENGER"])
    assert response.status_code == 404
    with SessionLocal() as db:
        demo_journey.scan(db)
        assert not db.scalars(select(DemoJourney)).all()


def test_concurrent_scanners_and_pause_keep_unique_monotonic_samples(demo):
    step(demo, "PREPARE")
    step(demo, "MOVE")
    finish_segment(demo)
    step(demo, "ARRIVE")
    step(demo, "START")
    step(demo, "MOVE")
    demo[1][0] += timedelta(seconds=2)

    def scan_once():
        with SessionLocal() as db:
            demo_journey.scan(db)

    with ThreadPoolExecutor(max_workers=3) as pool:
        jobs = [pool.submit(scan_once), pool.submit(scan_once), pool.submit(step, demo, "PAUSE")]
        for job in jobs:
            job.result(timeout=15)
    advance(demo, 2)
    data = state(demo)
    assert not data["moving"] and data["order"]["billing_status"] == "OBSERVING"
    with SessionLocal() as db:
        samples = db.scalars(
            select(TripSample)
            .where(TripSample.order_id == int(data["order"]["id"]))
            .order_by(TripSample.seq_no)
        ).all()
        assert [s.seq_no for s in samples] == list(range(len(samples)))
        assert all(s.quality == "VALID" for s in samples)
        assert float(samples[-1].cumulative_m) == pytest.approx(data["travelled_m"])


def test_sample_collision_rolls_back_and_next_cycle_recovers(demo, monkeypatch):
    from sqlalchemy.exc import IntegrityError

    step(demo, "PREPARE")
    step(demo, "MOVE")
    finish_segment(demo)
    step(demo, "ARRIVE")
    step(demo, "START")
    original = demo_journey.sample_locked

    def collide(db, order, run, now):
        run.travelled_m = 10
        raise IntegrityError(
            "sample", {}, Exception("UNIQUE constraint failed: trip_sample.order_id, trip_sample.seq_no")
        )

    monkeypatch.setattr(demo_journey, "sample_locked", collide)
    advance(demo, 2)
    assert state(demo)["travelled_m"] == 0
    monkeypatch.setattr(demo_journey, "sample_locked", original)
    advance(demo, 2)
    assert state(demo)["order"]["billing_status"] == "OBSERVING"


def test_guidance_uses_remaining_distance_speed_and_traffic(demo, monkeypatch):
    from types import SimpleNamespace

    from pydantic import SecretStr

    from app.integrations.amap import service as amap

    people, _, _, order = demo
    path = API + "/orders/" + order["id"] + "/guidance"
    data = step(demo, "PREPARE")

    def read_guidance():
        response = client.get(path, headers=people["PASSENGER"])
        assert response.status_code == 200, response.text
        return response.json()["data"]

    pickup_m = data["total_m"]
    service_m = data["order"]["service_route"]["distance_m"]
    scene = demo[2].split("/")[-1]
    scoped = client.get(path, params={"scenario_id": scene}, headers=people["DRIVER"])
    assert scoped.status_code == 200, scoped.text
    assert client.get(path, params={"scenario_id": scene}, headers=people["OTHER"]).status_code in (
        403,
        404,
    )
    base = read_guidance()
    assert "停靠" in base["message"]
    assert base["delivery_eta"]["method"] == "JOURNEY_SPEED"
    assert base["delivery_eta"]["duration_s"] == pytest.approx((pickup_m + service_m) / 12)
    step(demo, "MOVE")
    monkeypatch.setattr(settings, "amap_web_service_key", SecretStr("test"))

    def traffic(start, end, *, avoid_congestion):
        assert avoid_congestion
        return SimpleNamespace(distance_m=100, duration_s=20, updated_at=datetime.now(UTC))

    monkeypatch.setattr(amap, "driving", traffic)
    advance(demo, 2)
    current = state(demo)
    live = read_guidance()
    assert live["delivery_eta"]["method"] == "JOURNEY_TRAFFIC"
    assert live["delivery_eta"]["duration_s"] == pytest.approx(
        (pickup_m - current["travelled_m"] + service_m) / 5
    )


@pytest.mark.parametrize("paused", [False, True])
def test_change_destination_while_riding(demo, paused):
    people, _, _, order = demo
    path = "/orders/" + order["id"] + "/destination"
    before = state(demo)["order"]
    body = {"destination": before["origin"], "expected_version": before["version"]}
    call(people, path, body, status=409)
    call(people, path, body, role="OTHER", status=404)
    call(people, path, body, role="DRIVER", status=403)
    step(demo, "PREPARE")
    step(demo, "MOVE")
    finish_segment(demo)
    step(demo, "ARRIVE")
    step(demo, "START")
    step(demo, "MOVE")
    advance(demo, 2)
    if paused:
        step(demo, "PAUSE")
    old = state(demo)
    body["expected_version"] = old["order"]["version"]
    call(people, path, dict(body, destination=before["destination"]), status=422)
    key = uuid4().hex
    preview = call(people, path + "/preview", body)
    assert Decimal(preview["proposed"]["fare"]) >= 0
    assert preview["current"]["arrives_at"] and preview["proposed"]["arrives_at"]
    assert state(demo) == old
    changed = call(people, path, body, key=key)
    assert changed["version"] == body["expected_version"] + 1
    assert changed["destination"] == before["origin"]
    assert changed["estimated_fare"] == before["estimated_fare"]
    assert changed["quote_id"] == before["quote_id"]
    assert call(people, path, body, key=key) == changed
    call(people, path, body, status=409)
    new = state(demo)
    assert new["moving"] is not paused
    assert new["order"]["destination"] == changed["destination"]
    assert new["travelled_m"] == old["travelled_m"] > 0
    assert new["order"]["position"] == old["order"]["position"]
    assert new["travelled_path"][: len(old["travelled_path"])] == old["travelled_path"]
    if paused:
        assert new["target_m"] == new["travelled_m"]
        new = step(demo, "MOVE")
    assert new["target_m"] == pytest.approx(new["total_m"], abs=0.001)
    arrived = finish_segment(demo)
    assert arrived["travelled_m"] == pytest.approx(new["total_m"], abs=0.001)
    final = step(demo, "END")["order"]
    assert final["status"] == "WAIT_PAYMENT"
    assert final["actual_distance_m"] == pytest.approx(new["total_m"], abs=0.002)
    assert final["destination"] == changed["destination"]
    call(people, path, {**body, "expected_version": final["version"]}, status=409)
