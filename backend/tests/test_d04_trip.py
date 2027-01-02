"""D04 real transaction integration with an injected business clock and C05 inputs."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
import test_d03_orders as d03
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_d03_orders import API, client, command, create

from app.core.config import settings
from app.core.http import BusinessError
from app.db.session import SessionLocal
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import ReferenceDriving
from app.main import app
from app.modules.admin.models import PricingRuleVersion
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.intelligent.models import RouteQuote
from app.modules.order import observation, service, trip
from app.modules.order.fare import FareService
from app.modules.order.models import OrderStatusLog, OutboxEvent, RequestDedup, RideOrder, TripSample
from app.modules.order.observation import trip_observations
from app.modules.order.ports import PricingSnapshot
from app.modules.order.schemas import OrderDTO, PositionDTO

actors = d03.actors


@pytest.fixture
def clock(monkeypatch):
    current = [datetime.now(UTC).replace(tzinfo=None, microsecond=0) + timedelta(seconds=2)]
    # D03 接单和 D04 到达共用业务时钟，慢机器上的请求延迟不能让到达早于接单。
    monkeypatch.setattr(service, "utcnow", lambda: current[0])
    monkeypatch.setattr(trip, "utcnow", lambda: current[0])
    monkeypatch.setattr(observation, "utcnow", lambda: current[0])
    return current


def step(actors, order, action, key=None, **fields):
    if action == "start" and "boarding_code" not in fields:
        with SessionLocal() as db:
            row = db.get(RideOrder, int(order["id"]))
            fields["boarding_code"] = (row.boarding_code if row else None) or "0000"
    return client.post(
        API + f"/orders/{order['id']}/{action}",
        headers=actors["DRIVER"] | {"Idempotency-Key": key or uuid4().hex},
        json={"expected_version": order["version"], **fields},
    )


def started(actors):
    order = create(actors).json()["data"]
    response = command(actors, order, "accept")
    assert response.status_code == 200, response.text
    order = response.json()["data"]
    for action in ("arrive", "start"):
        response = step(actors, order, action)
        assert response.status_code == 200, response.text
        order = response.json()["data"]
    return order


def test_amap_start_preserves_provider_duration_and_rebases_arrival(actors, clock):
    order = create(actors).json()["data"]
    with SessionLocal.begin() as db:
        quoted = db.get(RouteQuote, int(order["quote_id"]))
        snapshot = dict(quoted.locations_json)
        snapshot["route"] = dict(snapshot["route"], source="AMAP")
        snapshot["eta"] = dict(snapshot["eta"], method="AMAP", duration_s=480, model_version=None)
        quoted.locations_json = snapshot
    order = command(actors, order, "accept").json()["data"]
    for action in ("arrive", "start"):
        response = step(actors, order, action)
        assert response.status_code == 200, response.text
        order = response.json()["data"]
    assert order["service_eta"]["method"] == "AMAP"
    assert order["service_eta"]["duration_s"] == 480
    arrival = datetime.fromisoformat(order["service_eta"]["estimated_arrival_at"])
    assert arrival == clock[0].replace(tzinfo=UTC) + timedelta(seconds=480)


def sample(
    actors,
    order,
    clock,
    seq,
    *,
    distance=None,
    lon=117.1,
    lat=39.1,
    source="SIMULATED",
    coord="GCJ02",
    at=None,
    received=None,
):
    moment = at or clock[0]
    # C05's caller takes the prescribed locks and commits its location + D samples together.
    with SessionLocal() as db:
        for account in sorted(actors["ids"][:2]):
            trip.lock(db, UserAccount, account)
        trip.lock(db, DriverProfile, actors["ids"][2])
        trip.lock(db, Vehicle, actors["ids"][3])
        trip.lock(db, RideOrder, int(order["id"]))
        result = trip_observations.record(
            db,
            order["id"],
            str(actors["ids"][2]),
            seq,
            PositionDTO(
                longitude=lon,
                latitude=lat,
                coord_system=coord,
                source=source,
                collected_at=moment.replace(tzinfo=UTC),
                received_at=(received or clock[0]).replace(tzinfo=UTC),
            ),
            trusted_cumulative_m=None if distance is None else Decimal(distance),
        )
        db.commit()
        return result


def travel(actors, order, clock, meters="13000", duration=1920):
    begin = clock[0]
    sample(actors, order, clock, 0, distance="0")
    for index in range(1, duration // 15 + 1):
        clock[0] = begin + timedelta(seconds=index * 15)
        sample(
            actors,
            order,
            clock,
            index,
            distance=str(Decimal(meters) * Decimal(index * 15) / Decimal(duration)),
        )


def test_trip_end_freezes_locked_bill_releases_driver_and_replays(actors, clock):
    order = started(actors)
    assert order["status"] == "IN_TRIP" and order["billing_status"] == "OBSERVING"
    assert order["started_at"] and order["actual_fare"] is None
    travel(actors, order, clock)
    # Later pricing publication/mutation must not change the order's stored pricing snapshot.
    with SessionLocal.begin() as db:
        pricing = db.get(PricingRuleVersion, int(order["pricing_rule_id"]))
        previous = pricing.base_fare
        pricing.base_fare = Decimal("999.00")
    try:
        response = step(actors, order, "end", key="end-once")
        assert response.status_code == 200, response.text
        ended = OrderDTO.model_validate(response.json()["data"]).model_dump(mode="json")
        assert ended["status"] == "WAIT_PAYMENT" and ended["billing_status"] == "FROZEN"
        assert ended["actual_distance_m"] == 13000 and ended["actual_duration_s"] == 1920
        assert ended["actual_fare"] == "32.60"  # 8 + 10*1.8 + 22*.3; D07 owns the 5 discount.
        assert ended["fare_difference"] == "24.60" and ended["observation_source"] == "SIMULATED"
        assert ended["payment_status"] is None and ended["paid_at"] is None
        repeat = step(actors, order, "end", key="end-once")
        assert repeat.status_code == 200 and repeat.json()["data"] == ended
        assert repeat.json()["trace_id"] != response.json()["trace_id"]
        assert step(actors, ended, "end").status_code == 409
        with SessionLocal() as db:
            assert db.get(DriverProfile, actors["ids"][2]).busy_order_id is None
            assert db.get(RideOrder, int(order["id"])).active_driver_id is None
            assert (
                db.scalar(select(func.count(OrderStatusLog.id)).filter_by(order_id=int(order["id"])))
                == 5
            )
            assert (
                db.scalar(select(func.count(OutboxEvent.id)).filter_by(aggregate_id=int(order["id"])))
                == 5
            )
        assert create(actors).status_code == 409  # WAIT_PAYMENT still occupies the passenger.
    finally:
        with SessionLocal.begin() as db:
            db.get(PricingRuleVersion, int(order["pricing_rule_id"])).base_fare = previous


def test_course_13km_32min_discount_example_and_pickup_independence(actors, clock):
    order = started(actors)
    with SessionLocal() as db:
        pricing = PricingSnapshot.model_validate(
            db.get(RouteQuote, int(order["quote_id"])).locations_json["pricing"]
        )
    assert FareService().calculate(pricing, Decimal(13000), Decimal(1920), Decimal(5)).total == "27.60"
    # No pickup samples or arrival waiting can contribute to the service cumulative distance.
    with pytest.raises(BusinessError) as error:
        sample(actors, order, clock, 0, at=clock[0] - timedelta(seconds=1))
    assert error.value.code == "INVALID_OBSERVATION_TIME"
    sample(actors, order, clock, 0, distance="0")
    clock[0] += timedelta(seconds=15)
    sample(actors, order, clock, 1, distance="0")
    ended = step(actors, order, "end").json()["data"]
    assert ended["actual_distance_m"] == 0 and ended["actual_duration_s"] == 15
    assert ended["actual_fare"] == "8.00"


@pytest.mark.parametrize("event", ["arrive", "start", "end"])
def test_roles_owner_expected_version_and_server_fields(actors, clock, event):
    order = started(actors)
    path = API + f"/orders/{order['id']}/{event}"
    for role in ("PASSENGER", "ADMIN", "OTHER"):
        response = client.post(
            path,
            headers=actors[role] | {"Idempotency-Key": uuid4().hex},
            json={
                "expected_version": order["version"],
                **({"boarding_code": "0123"} if event == "start" else {}),
            },
        )
        assert response.status_code == 403
    assert step(actors, order | {"version": 0}, event).status_code == 409
    assert step(actors, order, event, actual_fare="0.01").status_code == 422
    assert (
        client.post(
            path, headers=actors["DRIVER"], json={"expected_version": order["version"]}
        ).status_code
        == 422
    )


def test_state_sequence_arrive_start_and_replay_original_time(actors, clock):
    order = create(actors).json()["data"]
    assert step(actors, order, "arrive").status_code == 404
    order = command(actors, order, "accept").json()["data"]
    assert step(actors, order, "start").status_code == 409
    assert step(actors, order, "end").status_code == 409
    arrived = step(actors, order, "arrive", key="arrive-once").json()["data"]
    path = API + "/orders/" + arrived["id"]
    passenger = client.get(path, headers=actors["PASSENGER"]).json()["data"]
    code = passenger["boarding_code"]
    assert len(code) == 4 and code.isdigit()
    assert arrived["boarding_code"] is None
    assert client.get(path, headers=actors["DRIVER"]).json()["data"]["boarding_code"] is None
    wrong = f"{(int(code) + 1) % 10000:04d}"
    assert step(actors, arrived, "start", boarding_code=wrong).status_code == 422
    assert client.get(path, headers=actors["PASSENGER"]).json()["data"]["version"] == arrived["version"]
    clock[0] += timedelta(minutes=20)  # Waiting is before started_at.
    assert step(actors, order, "arrive", key="arrive-once").json()["data"] == arrived
    running = step(actors, arrived, "start", key="start-once").json()["data"]
    assert datetime.fromisoformat(running["started_at"]) - datetime.fromisoformat(
        arrived["arrived_at"]
    ) == timedelta(minutes=20)
    assert step(actors, arrived, "start", key="start-once").json()["data"] == running
    assert step(actors, running, "arrive").status_code == 409
    assert command(actors, running, "cancel", reason="载客中").status_code == 409


def test_missing_or_stale_observation_persists_review_without_bill_or_release(actors, clock):
    order = started(actors)
    response = step(actors, order, "end", key="review")
    assert response.status_code == 200, response.text
    reviewed = response.json()["data"]
    assert reviewed["billing_status"] == "REVIEW_REQUIRED" and reviewed["status"] == "IN_TRIP"
    assert reviewed["billing_review_reason"] == "MISSING_OBSERVATIONS"
    assert reviewed["actual_fare"] is None and reviewed["ended_at"] is None
    assert reviewed["status_history"][-1]["event"] == "BILLING_REVIEW"
    assert step(actors, order, "end", key="review").json()["data"] == reviewed
    with SessionLocal() as db:
        assert db.get(DriverProfile, actors["ids"][2]).busy_order_id == int(order["id"])
    sample(actors, reviewed, clock, 0, distance="0")
    clock[0] += timedelta(seconds=16)
    response = step(actors, reviewed, "end")
    assert response.json()["data"]["billing_review_reason"] == "STALE_END_OBSERVATION"


@pytest.mark.parametrize(
    "case", ["gap", "speed", "source", "coordinate", "reverse", "future", "delay", "nonzero"]
)
def test_suspicious_observations_never_freeze_automatic_bill(actors, clock, case):
    order = started(actors)
    if case == "nonzero":
        result = sample(actors, order, clock, 0, distance="100")
    else:
        sample(actors, order, clock, 0, distance="0")
        initial = clock[0]
        clock[0] += timedelta(seconds=31 if case == "gap" else 15)
        result = sample(
            actors,
            order,
            clock,
            1,
            distance="10000" if case == "speed" else None,
            source="REAL" if case == "source" else "SIMULATED",
            coord="WGS84" if case == "coordinate" else "GCJ02",
            at=initial
            if case == "reverse"
            else clock[0] + timedelta(seconds=10)
            if case == "future"
            else clock[0],
            received=clock[0] + timedelta(seconds=20) if case == "delay" else None,
        )
    assert result.quality == "SUSPECT"
    response = step(actors, order, "end")
    assert response.status_code == 200, response.text
    ended = response.json()["data"]
    assert ended["status"] == "IN_TRIP" and ended["billing_status"] == "REVIEW_REQUIRED"
    assert ended["actual_fare"] is None


def test_observation_dedup_real_geometry_and_no_order_version_per_point(actors, clock):
    order = started(actors)
    zero = sample(actors, order, clock, 0, source="REAL")
    assert zero.cumulative_m == 0
    again = sample(actors, order, clock, 0, source="REAL")
    assert again.replayed
    with pytest.raises(BusinessError) as collision:
        sample(actors, order, clock, 0, source="REAL", lon=117.2)
    assert collision.value.code == "OBSERVATION_CONFLICT"
    clock[0] += timedelta(seconds=15)
    point = sample(actors, order, clock, 1, source="REAL", lon=117.101)
    assert Decimal(85) < point.cumulative_m < Decimal(88)
    with SessionLocal() as db:
        assert db.get(RideOrder, int(order["id"])).version == order["version"]
        assert db.scalar(select(func.count(TripSample.id))) == 2
    ended = step(actors, order, "end").json()["data"]
    assert ended["observation_source"] == "REAL" and ended["billing_status"] == "FROZEN"


def test_end_injected_log_failure_rolls_back_bill_samples_remain_retryable(actors, clock, monkeypatch):
    order = started(actors)
    sample(actors, order, clock, 0, distance="0")
    clock[0] += timedelta(seconds=15)
    sample(actors, order, clock, 1, distance="100")
    real_emit = trip.emit

    def fail(*args, **kwargs):
        real_emit(*args, **kwargs)
        raise RuntimeError("injected D04 failure")

    monkeypatch.setattr(trip, "emit", fail)
    with TestClient(app, raise_server_exceptions=False) as failing:
        response = failing.post(
            API + f"/orders/{order['id']}/end",
            headers=actors["DRIVER"] | {"Idempotency-Key": "retry-end"},
            json={"expected_version": order["version"]},
        )
        assert response.status_code == 500
    with SessionLocal() as db:
        row = db.get(RideOrder, int(order["id"]))
        assert row.actual_fare is None and row.ended_at is None and row.status == "IN_TRIP"
        assert db.get(DriverProfile, actors["ids"][2]).busy_order_id == row.id
        assert (
            db.scalar(select(RequestDedup).filter_by(action="order.end", request_key="retry-end"))
            is None
        )
    monkeypatch.setattr(trip, "emit", real_emit)
    assert step(actors, order, "end", key="retry-end").json()["data"]["billing_status"] == "FROZEN"


def test_simulation_and_cumulative_inputs_rejected_in_production(actors, clock, monkeypatch):
    order = started(actors)
    monkeypatch.setattr(settings, "app_env", "production")
    with pytest.raises(BusinessError) as error:
        sample(actors, order, clock, 0, distance="0")
    assert error.value.code == "INVALID_OBSERVATION_SOURCE"
    with pytest.raises(BusinessError):
        sample(actors, order, clock, 0, source="REAL", distance="0")


def test_other_driver_cannot_advance_bound_order(actors, clock):
    order = started(actors)
    with SessionLocal.begin() as db:
        other = db.scalar(select(UserAccount).filter_by(phone="19803000001"))
        other.role = "DRIVER"
    for action in ("arrive", "start", "end"):
        response = client.post(
            API + f"/orders/{order['id']}/{action}",
            headers=actors["OTHER"] | {"Idempotency-Key": uuid4().hex},
            json={
                "expected_version": order["version"],
                **({"boarding_code": "0123"} if action == "start" else {}),
            },
        )
        assert response.status_code == 404


def test_start_refreshes_eta_and_missing_basis_is_explicitly_unavailable(actors, clock):
    order = create(actors).json()["data"]
    order = command(actors, order, "accept").json()["data"]
    order = step(actors, order, "arrive").json()["data"]
    with SessionLocal.begin() as db:
        quote = db.get(RouteQuote, int(order["quote_id"]))
        quote.locations_json = quote.locations_json | {"historical_basis": None}
    running = step(actors, order, "start").json()["data"]
    assert running["service_eta"]["method"] == "UNAVAILABLE"
    assert running["service_eta"]["duration_s"] is None
    assert running["service_eta"]["estimated_arrival_at"] is None
    assert running["estimated_fare"] == order["estimated_fare"]


def test_pickup_position_is_not_retimed_as_service_baseline(actors, clock):
    from sqlalchemy import delete

    from app.modules.driver.models import DriverLocation

    order = create(actors).json()["data"]
    order = command(actors, order, "accept").json()["data"]
    order = step(actors, order, "arrive").json()["data"]
    with SessionLocal.begin() as db:
        db.add(
            DriverLocation(
                driver_id=actors["ids"][2],
                longitude=Decimal("117.1"),
                latitude=Decimal("39.1"),
                coord_system="GCJ02",
                source="SIMULATED",
                collected_at=clock[0] - timedelta(seconds=5),
                received_at=clock[0],
            )
        )
    try:
        running = step(actors, order, "start").json()["data"]
        with SessionLocal() as db:
            assert db.scalar(select(func.count(TripSample.id))) == 0
        assert running["observation_source"] is None
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(DriverLocation).filter_by(driver_id=actors["ids"][2]))


def test_c05_http_upload_uses_real_d04_observations_and_freezes_bill(actors, clock, monkeypatch):
    """Merged C05 must call the real service, including retry/sequence semantics."""
    from sqlalchemy import delete

    from app.modules.driver import service as driver_service
    from app.modules.driver.models import DriverLocation

    monkeypatch.setattr(driver_service, "utcnow", lambda: clock[0])
    assert driver_service._trip_observations() is trip_observations
    order = started(actors)

    def upload(longitude):
        return client.post(
            API + "/drivers/me/locations",
            headers=actors["DRIVER"],
            json={
                "longitude": longitude,
                "latitude": 39.1,
                "coord_system": "GCJ02",
                "source": "SIMULATED",
                "collected_at": clock[0].replace(tzinfo=UTC).isoformat(),
            },
        )

    try:
        first = upload(117.1)
        assert first.status_code == 200, first.text
        assert first.json()["data"]["status"] == "ACCEPTED"
        clock[0] += timedelta(seconds=15)
        second = upload(117.101)
        assert second.status_code == 200, second.text
        repeated = upload(117.101)
        assert repeated.status_code == 200 and repeated.json()["data"] == second.json()["data"]
        with SessionLocal() as db:
            samples = db.scalars(
                select(TripSample).filter_by(order_id=int(order["id"])).order_by(TripSample.seq_no)
            ).all()
            assert [sample.seq_no for sample in samples] == [0, 1]
            assert all(sample.input_digest and sample.received_at for sample in samples)
            assert Decimal(85) < samples[-1].cumulative_m < Decimal(88)
        ended = step(actors, order, "end")
        assert ended.status_code == 200, ended.text
        bill = ended.json()["data"]
        assert bill["status"] == "WAIT_PAYMENT" and bill["billing_status"] == "FROZEN"
        assert bill["actual_duration_s"] == 15 and bill["actual_fare"] == "8.00"
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(DriverLocation).filter_by(driver_id=actors["ids"][2]))


def test_real_destination_uses_latest_driver_fix_and_preserves_quote(actors, clock, monkeypatch):
    order = started(actors)
    driver_id = actors["ids"][2]
    with SessionLocal.begin() as db:
        quote = db.get(RouteQuote, int(order["quote_id"]))
        original = dict(quote.locations_json)
        original["route"] = dict(original["route"], source="AMAP")
        quote.locations_json = original
        loc = db.get(DriverLocation, driver_id)
        old = {c.name: getattr(loc, c.name) for c in DriverLocation.__table__.columns} if loc else None
        db.merge(
            DriverLocation(
                driver_id=driver_id,
                order_id=int(order["id"]),
                longitude=117.102,
                latitude=39.1,
                coord_system="GCJ02",
                source="REAL",
                collected_at=clock[0],
                received_at=clock[0],
            )
        )
    path = API + "/orders/" + order["id"]
    body = json.loads((Path(__file__).parent / "fixtures/change-destination.json").read_text("utf-8"))
    body["expected_version"] = order["version"]
    dest = body["destination"]
    calls = []

    def road(start, end, *, avoid_congestion):
        assert avoid_congestion and start.longitude == 117.102 and end.longitude == dest["longitude"]
        calls.append(1)
        return ReferenceDriving(
            source="AMAP",
            polyline=[start, end],
            distance_m=980,
            duration_s=124,
            updated_at=clock[0].replace(tzinfo=UTC),
        )

    monkeypatch.setattr(amap, "driving", road)

    def send():
        return client.post(
            path + "/destination",
            headers=actors["PASSENGER"] | {"Idempotency-Key": "real-reroute-unique-key"},
            json=body,
        )

    try:
        clock[0] += timedelta(seconds=16)
        assert send().status_code == 409 and not calls
        clock[0] -= timedelta(seconds=16)
        response = send()
        assert response.status_code == 200, response.text
        assert send().json()["data"] == response.json()["data"] and calls == [1]
        for role in ("PASSENGER", "DRIVER"):
            updated = client.get(path, headers=actors[role]).json()["data"]
            assert updated["destination"] == dest and updated["service_eta"]["duration_s"] == 124
            assert (
                updated["service_route"]["distance_m"] == 980
                and updated["pricing_rule_id"] == order["pricing_rule_id"]
            )
        with SessionLocal() as db:
            assert db.get(RouteQuote, int(order["quote_id"])).locations_json == original
    finally:
        with SessionLocal.begin() as db:
            if old:
                db.merge(DriverLocation(**old))
            else:
                db.delete(db.get(DriverLocation, driver_id))
