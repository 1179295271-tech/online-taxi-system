"""Real supply and simulator commands stay in their own workspaces."""
# ruff: noqa: F811

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import delete, select
from test_city_dispatch import API, actors, book, call, client, fleet  # noqa: F401
from test_live_experience import provider

from app.db.session import SessionLocal
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.intelligent.models import DemoJourney, RoadNetwork, RoadNode
from app.modules.order import demo_journey, observation, payment, service, trip
from app.modules.order.models import PaymentRecord, RequestDedup, SettlementEntry, TripSample
from app.modules.passenger.models import Review


@pytest.fixture(autouse=True)
def cleanup(fleet):
    with SessionLocal() as db:
        preference = db.get(DriverProfile, fleet["ids"][2]).dispatch_preference
    yield
    from app.main import app
    from app.modules.order import router

    app.dependency_overrides.pop(router.available_payment_port, None)
    from sqlalchemy import update

    from app.modules.intelligent.models import RouteQuote
    from app.modules.order.models import (
        DispatchOffer,
        OrderStatusLog,
        OutboxEvent,
        PromotionHold,
        RideOrder,
    )

    with SessionLocal.begin() as db:
        db.execute(
            delete(RequestDedup).where(RequestDedup.action.in_(("review.submit", "payment.initiate")))
        )
        db.execute(update(DriverProfile).values(busy_order_id=None, pending_offer_id=None))
        db.get(DriverProfile, fleet["ids"][2]).dispatch_preference = preference
        for model in (
            Review,
            SettlementEntry,
            PaymentRecord,
            TripSample,
            DemoJourney,
            DispatchOffer,
            OrderStatusLog,
            OutboxEvent,
            PromotionHold,
            RideOrder,
            RouteQuote,
        ):
            db.execute(delete(model))
        identity = db.scalar(select(RoadNetwork.id).where(RoadNetwork.version_tag == "amap-driving-v1"))
        if identity:
            db.execute(delete(RoadNode).where(RoadNode.network_id == identity))
            db.execute(delete(RoadNetwork).where(RoadNetwork.id == identity))


def create_empty(fleet):
    return call(
        fleet,
        "/city/scenarios",
        {
            "city": "天津",
            "center": {"longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02"},
            "drivers": 0,
            "mode": "HALL",
            "automatic": False,
        },
        status=201,
    )


def test_road_traffic_skips_missing_roads_and_preserves_turns(monkeypatch):
    from app.core.http import BusinessError
    from app.modules.intelligent import experience_fleet
    from app.modules.intelligent.routing import ground_distance
    from app.modules.intelligent.schemas import PointDTO

    start = PointDTO(longitude=117.2, latitude=39.1, coord_system="GCJ02")
    corner = start.model_copy(update={"longitude": 117.2001})
    end = corner.model_copy(update={"latitude": 39.102})
    first = ground_distance(start, corner)
    motion = experience_fleet.road_window(
        [start, corner, end], [0, first, first + ground_distance(corner, end)], 0, 5
    )
    assert len(motion) == 3
    assert motion[1]["position"].model_dump() == corner.model_dump()
    assert motion[0]["heading"] == 90 and motion[1]["heading"] == 0
    assert motion[-1]["position"].longitude == corner.longitude

    def unavailable(*args, **kwargs):
        raise BusinessError(503, "MAP_UNAVAILABLE", "道路服务不可用")

    monkeypatch.setattr(experience_fleet, "road_lane", unavailable)
    assert experience_fleet.road_traffic(start, 10) == []


def test_paired_passenger_fleet_moves_and_driver_can_accept(fleet, monkeypatch):
    from app.core.config import settings
    from app.modules.intelligent.experience_fleet import preview, road_traffic
    from app.modules.intelligent.routing import ground_distance
    from app.modules.intelligent.schemas import PointDTO

    provider(monkeypatch)
    monkeypatch.setattr(settings, "app_env", "development")
    monkeypatch.setattr(settings, "experience_passenger_id", fleet["ids"][0])
    monkeypatch.setattr(settings, "experience_driver_account_id", fleet["ids"][1])
    for lng, lat in [(117.2, 39.1), (104.1, 30.6)]:
        origin = PointDTO(longitude=lng, latitude=lat, coord_system="GCJ02")
        with SessionLocal() as db:
            cars = preview(db, origin, 10)
            later = preview(db, origin, 15)
        paired = next(car for car in cars if car["paired"])
        assert paired["position"] == min(
            (car["position"] for car in cars), key=lambda p: ground_distance(origin, p)
        )
        assert 2 <= len(cars) <= 10 and all(car["name"] == "附近车辆" for car in cars)
        assert sum(car["paired"] for car in cars) == 1
        counts = {len(road_traffic(origin, t)) for t in range(0, 7200, 100)}
        assert min(counts) < 6 < max(counts)
        assert [car["id"] for car in cars] == [car["id"] for car in road_traffic(origin, 10)]
        new_positions = {car["id"]: car for car in later}
        continuing = [car for car in cars if car["id"] in new_positions]
        assert continuing
        for car in continuing:
            moved = new_positions[car["id"]]
            assert car["position"] != moved["position"]
            assert car["motion"][0]["position"] == car["position"]
            assert ground_distance(car["position"], moved["position"]) <= 31
    query = {"longitude": lng, "latitude": lat}
    assert 2 <= len(get(fleet, "/map/nearby-vehicles", **query)["experience"]) <= 10
    assert get(fleet, "/map/nearby-vehicles", role="OTHER", **query)["experience"] is None
    kind = paired["vehicle_type_id"]
    driver_id = str(fleet["ids"][2])
    quote = call(
        fleet,
        "/quotes/driving",
        {
            "origin": dict(origin.model_dump(), name="上车点"),
            "destination": dict(origin.model_dump(), longitude=lng + 0.01, name="目的地"),
            "vehicle_type_id": kind,
            "departure_at": datetime.now(UTC).isoformat(),
        },
        status=201,
    )
    order = call(fleet, "/orders", {"quote_id": quote["quote_id"], "type": "IMMEDIATE"}, status=201)
    scene_id = get(fleet, "/drivers/me/workspace", role="DRIVER")["experience_scene_id"]
    assert scene_id == order["scenario_id"] and get(fleet, "/orders")["total"] == 0
    assert get(fleet, "/drivers/me/workspace", role="DRIVER")["scenario_id"] is None
    call(fleet, "/drivers/me/online", {"online": False}, role="DRIVER")
    listed = get(fleet, "/drivers/me/hall", role="DRIVER")
    assert any(item["id"] == order["id"] and item["paired_experience"] for item in listed["items"])
    path = f"/orders/{order['id']}/accept"
    with monkeypatch.context() as other_config:
        other_config.setattr(settings, "experience_driver_account_id", fleet["ids"][1] + 1000)
        call(fleet, path, {"expected_version": order["version"]}, role="DRIVER", status=404)
    call(fleet, path, {"expected_version": order["version"] + 1}, role="DRIVER", status=409)
    assert get(fleet, "/drivers/me/workspace", role="DRIVER")["scenario_id"] is None
    assert not get(fleet, "/drivers/me", role="DRIVER")["online"]
    accepted = call(fleet, path, {"expected_version": order["version"]}, role="DRIVER")
    assert accepted["status"] == "ACCEPTED" and accepted["driver"]["id"] == driver_id
    assert accepted["scenario_id"] == scene_id
    state = get(fleet, "/city/current", role="DRIVER")
    from app.modules.intelligent.models import RouteQuote

    with SessionLocal() as db:
        frozen = db.get(RouteQuote, int(quote["quote_id"])).locations_json["driver_pickup"]
    assert ground_distance(PointDTO(**state["drivers"][0]["position"]), PointDTO(**frozen)) < 1
    monkeypatch.setattr(settings, "app_env", "production")
    assert get(fleet, "/map/nearby-vehicles", **query)["experience"] is None


def get(fleet, path, role="PASSENGER", **params):
    response = client.get(API + path, headers=fleet[role], params=params)
    assert response.status_code == 200, response.text
    return response.json()["data"]


def test_explicit_example_route_uses_scene_graph_with_configured_map(fleet, monkeypatch):
    from pydantic import SecretStr

    from app.core.config import settings
    from app.modules.intelligent import city

    monkeypatch.setattr(settings, "amap_web_service_key", SecretStr("test-placeholder"))

    def unexpected(*args):
        pytest.fail("example route should use its own road network")

    monkeypatch.setattr(city.amap, "driving", unexpected)
    scene = create_empty(fleet)
    quote = call(
        fleet,
        "/city/scenarios/" + scene["id"] + "/quotes?preset_route=true",
        {
            "origin": scene["stops"][4],
            "destination": scene["stops"][5],
            "vehicle_type_id": scene["vehicle_type_id"],
            "departure_at": datetime.now(UTC).isoformat(),
        },
        status=201,
    )
    assert quote["route"]["source"] != "AMAP"


def test_empty_scene_join_driver_controls_own_full_trip_and_leave(fleet, monkeypatch, tmp_path):
    from app.core.config import settings

    monkeypatch.setattr(settings, "amap_web_service_key", None)
    with SessionLocal.begin() as db:
        db.get(DriverProfile, fleet["ids"][2]).dispatch_preference = "HALL"
    scene = create_empty(fleet)
    assert scene["drivers"] == [] and not scene["automatic"]
    path, order = book(fleet, scene)
    assert order["scenario_id"] == scene["id"]
    assert get(fleet, "/me/active-order") is None
    assert get(fleet, "/me/active-order", mode="SIMULATION")["id"] == order["id"]
    assert get(fleet, "/orders")["total"] == 0
    assert get(fleet, "/orders", mode="SIMULATION")["total"] == 1
    assert get(fleet, "/orders", mode="ALL")["items"][0]["is_example"] is True
    scene = call(fleet, "/city/join", {"scenario_id": scene["id"]}, role="DRIVER")
    driver = next(d for d in scene["drivers"] if not d["simulated"])
    assert driver["preference"] == "HALL"
    # Rejoining is idempotent and doesn't reset a driver's live trip.
    assert len(call(fleet, "/city/join", {"scenario_id": scene["id"]}, role="DRIVER")["drivers"]) == 1
    scene = call(
        fleet,
        path + "/respond",
        {
            "driver_id": driver["id"],
            "order_id": order["id"],
            "expected_version": order["version"],
            "action": "ACCEPT",
        },
        role="DRIVER",
    )
    state = get(fleet, path + "/journeys/" + order["id"])

    def step(action, role="DRIVER", status=200):
        nonlocal state
        body = {
            **(
                {"boarding_code": get(fleet, "/orders/" + order["id"])["boarding_code"]}
                if action == "START"
                else {}
            ),
            "action": action,
            "order_id": order["id"],
            "expected_version": state["order"]["version"],
            "expected_revision": state["revision"],
        }
        result = call(fleet, path + "/journey-step", body, role=role, status=status)
        if status == 200:
            state = result
        return result

    step("PREPARE", role="PASSENGER", status=403)
    now = [datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=1)]
    for module in (demo_journey, service, trip, observation, payment):
        monkeypatch.setattr(module, "utcnow", lambda: now[0])
    step("PREPARE")
    step("MOVE")

    def finish():
        nonlocal state
        for _ in range(100):
            now[0] += timedelta(seconds=5)
            with SessionLocal() as db:
                demo_journey.scan(db)
            state = get(fleet, path + "/journeys/" + order["id"])
            if not state["moving"]:
                return
        pytest.fail("journey did not finish segment")

    finish()
    step("ARRIVE")
    step("START")
    call(fleet, "/city/leave", role="DRIVER", status=409)
    step("MOVE")
    finish()
    assert state["travelled_m"] == pytest.approx(state["total_m"], abs=0.001)
    step("END")
    assert state["order"]["status"] == "WAIT_PAYMENT"
    assert state["order"]["observation_source"] == "SIMULATED"
    from app.integrations.payment.adapter import TestPaymentAdapter
    from app.main import app
    from app.modules.order import router

    app.dependency_overrides[router.available_payment_port] = lambda: TestPaymentAdapter(
        tmp_path / "channel.db"
    )
    with SessionLocal() as db:
        rating = db.get(DriverProfile, fleet["ids"][2]).rating
    paid = call(fleet, "/orders/" + order["id"] + "/payments", {"channel": "TEST"}, status=201)
    assert paid["status"] == "SUCCEEDED"
    call(
        fleet, "/orders/" + order["id"] + "/reviews", {"score": 5, "content": "双端模拟验收"}, status=201
    )
    assert get(fleet, "/drivers/me/income", role="DRIVER")["summary"]["entry_count"] == 0
    assert (
        get(fleet, "/drivers/me/income", role="DRIVER", mode="SIMULATION")["summary"]["entry_count"] == 1
    )
    profile = get(fleet, "/drivers/me", role="DRIVER")
    assert profile["simulation_average_score"] == "5.00" and profile["average_score"] is None
    assert get(fleet, "/orders/" + order["id"])["driver"]["average_score"] == "5.00"
    assert get(fleet, "/drivers/me/reviews", role="DRIVER")["total"] == 0
    assert get(fleet, "/drivers/me/reviews", role="DRIVER", mode="SIMULATION")["total"] == 1
    with SessionLocal() as db:
        assert db.get(DriverProfile, fleet["ids"][2]).rating == rating
    call(fleet, "/city/leave", role="DRIVER")
    workspace = get(fleet, "/drivers/me/workspace", role="DRIVER")
    assert workspace["scenario_id"] is None and workspace["position"] is None
    assert not get(fleet, "/drivers/me", role="DRIVER")["online"]
    assert get(fleet, "/drivers/me/dispatch-preference", role="DRIVER")["mode"] == "HALL"
    with SessionLocal.begin() as db:
        db.execute(delete(TripSample))
        db.execute(delete(DemoJourney))


def real_location(fleet, *, source="REAL", age=0, longitude=117.101):
    with SessionLocal.begin() as db:
        row = db.get(DriverLocation, fleet["ids"][2])
        if row is None:
            row = DriverLocation(driver_id=fleet["ids"][2])
            db.add(row)
        row.longitude, row.latitude = longitude, 39.1
        row.source, row.coord_system = source, "GCJ02"
        row.collected_at = row.received_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(
            seconds=age
        )


def test_nearby_only_fresh_real_qualified_idle_supply_and_no_scene_accounts(fleet):
    scene = create_empty(fleet)

    def visible():
        return get(fleet, "/map/nearby-vehicles", longitude=117.1, latitude=39.1)["vehicles"]

    real_location(fleet)
    assert len(visible()) == 1
    assert set(visible()[0]) == {"id", "position", "vehicle_type_id"}
    real_location(fleet, source="SIMULATED")
    assert not visible()
    real_location(fleet, age=20)
    assert not visible()
    real_location(fleet, longitude=118)
    assert not visible()
    real_location(fleet)
    call(fleet, "/city/join", {"scenario_id": scene["id"]}, role="DRIVER")
    real_location(fleet)  # A forged fresh REAL row still cannot expose a scene member.
    assert not visible()
    response = client.post(
        API + "/drivers/me/locations",
        headers=fleet["DRIVER"],
        json={
            "longitude": 117.1,
            "latitude": 39.1,
            "coord_system": "GCJ02",
            "source": "REAL",
            "collected_at": datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 409
    call(fleet, "/city/leave", role="DRIVER")


def test_regular_hall_and_accept_enforce_same_radius_and_real_source(fleet, monkeypatch):
    provider(monkeypatch)
    with SessionLocal.begin() as db:
        driver = db.get(DriverProfile, fleet["ids"][2])
        driver.dispatch_preference = "HALL"
        kind = db.get(Vehicle, fleet["ids"][3]).vehicle_type_id
    quoted = call(
        fleet,
        "/quotes/driving",
        {
            "origin": {
                "name": "实际起点",
                "longitude": 117.1,
                "latitude": 39.1,
                "coord_system": "GCJ02",
            },
            "destination": {
                "name": "实际终点",
                "longitude": 117.108,
                "latitude": 39.1,
                "coord_system": "GCJ02",
            },
            "vehicle_type_id": str(kind),
            "departure_at": datetime.now(UTC).isoformat(),
        },
        status=201,
    )
    order = call(fleet, "/orders", {"quote_id": quoted["quote_id"], "type": "IMMEDIATE"}, status=201)
    body = {"expected_version": order["version"]}
    for source, longitude in [("SIMULATED", 117.101), ("REAL", 118)]:
        real_location(fleet, source=source, longitude=longitude)
        assert not get(fleet, "/drivers/me/hall", role="DRIVER")["items"]
        call(fleet, "/orders/" + order["id"] + "/accept", body, role="DRIVER", status=409)
    real_location(fleet)
    assert len(get(fleet, "/drivers/me/hall", role="DRIVER")["items"]) == 1
    accepted = call(fleet, "/orders/" + order["id"] + "/accept", body, role="DRIVER")
    assert accepted["status"] == "ACCEPTED" and accepted["scenario_id"] is None
    call(
        fleet,
        "/orders/" + order["id"] + "/cancel",
        {"expected_version": accepted["version"], "reason": "验证完成"},
    )
    # The shared fixture removes quotes before deleting this provider endpoint registry.
    with SessionLocal.begin() as db:
        from app.modules.intelligent.models import RouteQuote
        from app.modules.order.models import OrderStatusLog, OutboxEvent, RideOrder

        db.execute(delete(OutboxEvent))
        db.execute(delete(OrderStatusLog))
        db.execute(delete(RideOrder))
        db.execute(delete(RouteQuote))
        identity = db.scalar(select(RoadNetwork.id).where(RoadNetwork.version_tag == "amap-driving-v1"))
        if identity:
            db.execute(delete(RoadNode).where(RoadNode.network_id == identity))
            db.execute(delete(RoadNetwork).where(RoadNetwork.id == identity))


def test_driver_switches_accepted_regular_order_and_finishes_same_order(fleet, monkeypatch, tmp_path):
    from app.core.config import settings
    from app.integrations.payment.adapter import TestPaymentAdapter
    from app.main import app
    from app.modules.order import router

    provider(monkeypatch)
    app.dependency_overrides[router.available_payment_port] = lambda: TestPaymentAdapter(
        tmp_path / "channel.db"
    )
    with SessionLocal.begin() as db:
        kind = db.get(Vehicle, fleet["ids"][3]).vehicle_type_id
    start = {"name": "上车点", "longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02"}
    quote = call(
        fleet,
        "/quotes/driving",
        {
            "origin": start,
            "destination": dict(start, longitude=117.108, name="目的地"),
            "vehicle_type_id": str(kind),
            "departure_at": datetime.now(UTC).isoformat(),
        },
        status=201,
    )
    order = call(fleet, "/orders", {"quote_id": quote["quote_id"], "type": "IMMEDIATE"}, status=201)
    real_location(fleet, longitude=117.1)
    url = "/orders/" + order["id"]
    accepted = call(fleet, url + "/accept", {"expected_version": order["version"]}, role="DRIVER")
    read_url = "/city/driver-orders/" + order["id"] + "/journey"
    state = get(fleet, read_url, role="DRIVER")
    assert not accepted["driver_simulation"] and state["phase"] is None
    now = [datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=1)]
    for module in (demo_journey, service, trip, observation, payment):
        monkeypatch.setattr(module, "utcnow", lambda: now[0])

    def step(action):
        nonlocal state
        body = {
            **(
                {"boarding_code": get(fleet, "/orders/" + order["id"])["boarding_code"]}
                if action == "START"
                else {}
            ),
            "action": action,
            "order_id": order["id"],
            "expected_version": state["order"]["version"],
            "expected_revision": state["revision"],
        }
        state = call(fleet, "/city/driver-orders/journey-step", body, role="DRIVER")
        assert state["order"]["id"] == order["id"]

    assert client.get(API + read_url, headers=fleet["PASSENGER"]).status_code == 403
    step("PREPARE")
    assert state["order"]["driver_simulation"] and state["order"]["scenario_id"] is None
    assert not get(fleet, "/orders", mode="REAL")["total"]
    assert get(fleet, "/me/active-order", mode="ALL")["id"] == order["id"]
    call(
        fleet,
        url + "/arrive",
        {"expected_version": state["order"]["version"]},
        role="DRIVER",
        status=409,
    )
    step("ARRIVE")
    step("START")
    assert not state["travelled_path"]
    step("MOVE")
    for _ in range(240):
        now[0] += timedelta(seconds=5)
        with SessionLocal() as db:
            demo_journey.scan(db)
        state = get(fleet, read_url, role="DRIVER")
        if not state["moving"]:
            break
    assert state["travelled_m"] == pytest.approx(state["total_m"], abs=0.001)
    assert len(state["travelled_path"]) >= 2
    assert state["travelled_path"][0] == state["route"]["polyline"][0]
    guidance = get(fleet, url + "/guidance")
    assert guidance["travelled_paths"] == [state["travelled_path"]]
    step("END")
    assert state["order"]["observation_source"] == "SIMULATED"
    assert state["order"]["billing_status"] == "FROZEN"
    paid = call(fleet, url + "/payments", {"channel": "TEST"}, status=201)
    assert paid["status"] == "SUCCEEDED"
    assert get(fleet, "/drivers/me/income", role="DRIVER")["summary"]["entry_count"] == 0
    assert (
        get(fleet, "/drivers/me/income", role="DRIVER", mode="SIMULATION")["summary"]["entry_count"] == 1
    )
    assert get(fleet, "/orders", mode="ALL")["total"] == 1
    monkeypatch.setattr(settings, "app_env", "production")
    assert client.get(API + read_url, headers=fleet["DRIVER"]).status_code == 404
