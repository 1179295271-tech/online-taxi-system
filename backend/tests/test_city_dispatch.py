"""HTTP integration: owned fleets, real offers, rejection, replay and hall arbitration."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from sqlalchemy import delete, select, update
from test_d03_orders import API, actors, client  # noqa: F401

from app.db.session import SessionLocal
from app.modules.admin.models import PricingRuleVersion, Promotion, PromotionVersion, VehicleType
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.driver.models import DriverLocation, DriverProfile, DriverShift, Vehicle
from app.modules.intelligent.models import CityScenario, RoadEdge, RoadNetwork, RoadNode, RouteQuote
from app.modules.order.dispatch import DispatchService
from app.modules.order.models import (
    DispatchOffer,
    OrderStatusLog,
    OutboxEvent,
    PromotionHold,
    PromotionQuota,
    RequestDedup,
    RideOrder,
)


@pytest.fixture
def fleet(actors):  # noqa: F811
    with SessionLocal() as db:
        original_types = set(db.scalars(select(VehicleType.id)))
        original_promotions = set(db.scalars(select(Promotion.id)))
    yield actors
    # Remove only the scenes and simulated identities created by these tests.
    with SessionLocal.begin() as db:
        scenes = list(db.scalars(select(CityScenario)))
        networks = [s.network_id for s in scenes]
        entries = [e for s in scenes for e in s.fleet_json if e["simulated"]]
        drivers = [e["driver_id"] for e in entries]
        accounts = [e["account_id"] for e in entries]
        orders = list(
            db.scalars(
                select(RideOrder.id)
                .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
                .where(RouteQuote.network_id.in_(networks))
            )
        )
        db.execute(
            update(DriverProfile)
            .where(DriverProfile.id.in_(drivers + [actors["ids"][2]]))
            .values(busy_order_id=None, pending_offer_id=None, active_vehicle_id=None)
        )
        db.execute(
            delete(DriverLocation).where(DriverLocation.driver_id.in_(drivers + [actors["ids"][2]]))
        )
        db.execute(delete(DriverShift).where(DriverShift.driver_id.in_(drivers + [actors["ids"][2]])))
        db.execute(delete(DispatchOffer).where(DispatchOffer.order_id.in_(orders)))
        db.execute(delete(OrderStatusLog).where(OrderStatusLog.order_id.in_(orders)))
        db.execute(delete(OutboxEvent).where(OutboxEvent.aggregate_id.in_(orders)))
        db.execute(delete(PromotionHold).where(PromotionHold.order_id.in_(orders)))
        db.execute(delete(RideOrder).where(RideOrder.id.in_(orders)))
        db.execute(delete(RouteQuote).where(RouteQuote.network_id.in_(networks)))
        db.execute(
            delete(RequestDedup).where(RequestDedup.account_scope.in_([str(a) for a in accounts]))
        )
        db.execute(delete(AuthSession).where(AuthSession.account_id.in_(accounts)))
        db.execute(delete(Vehicle).where(Vehicle.driver_id.in_(drivers)))
        db.execute(delete(DriverProfile).where(DriverProfile.id.in_(drivers)))
        db.execute(delete(CityScenario).where(CityScenario.network_id.in_(networks)))
        db.execute(delete(RoadEdge).where(RoadEdge.network_id.in_(networks)))
        db.execute(delete(RoadNode).where(RoadNode.network_id.in_(networks)))
        db.execute(delete(RoadNetwork).where(RoadNetwork.id.in_(networks)))
        db.execute(delete(UserAccount).where(UserAccount.id.in_(accounts)))
        added_promotions = list(
            db.scalars(select(Promotion.id).where(~Promotion.id.in_(original_promotions)))
        )
        db.execute(delete(PromotionQuota).where(PromotionQuota.promotion_id.in_(added_promotions)))
        db.execute(delete(PromotionVersion).where(PromotionVersion.promotion_id.in_(added_promotions)))
        db.execute(delete(Promotion).where(Promotion.id.in_(added_promotions)))
        added_types = list(db.scalars(select(VehicleType.id).where(~VehicleType.id.in_(original_types))))
        db.execute(delete(PricingRuleVersion).where(PricingRuleVersion.vehicle_type_id.in_(added_types)))
        db.execute(delete(VehicleType).where(VehicleType.id.in_(added_types)))


def call(fleet, path, body=None, role="PASSENGER", key=None, status=200):
    response = client.post(
        API + path, headers=fleet[role] | {"Idempotency-Key": key or uuid4().hex}, json=body
    )
    assert response.status_code == status, response.text
    return response.json().get("data")


def create(fleet, mode="PLATFORM"):
    return call(
        fleet,
        "/city/scenarios",
        {
            "city": "杭州",
            "center": {"longitude": 120.15507, "latitude": 30.274084, "coord_system": "GCJ02"},
            "drivers": 4,
            "mode": mode,
        },
        status=201,
    )


def book(fleet, scene):
    path = "/city/scenarios/" + scene["id"]
    body = {
        "origin": scene["stops"][4],
        "destination": scene["stops"][2],
        "vehicle_type_id": scene["vehicle_type_id"],
        "departure_at": datetime.now(UTC).isoformat(),
    }
    quote = call(fleet, path + "/quotes", body, status=201)
    order = call(
        fleet, path + "/orders", {"quote_id": quote["quote_id"], "type": "IMMEDIATE"}, status=201
    )
    return path, order


def test_platform_reject_redispatch_accept_replay_and_scope(fleet):
    scene = create(fleet)
    assert len(scene["drivers"]) == 4 and scene["synthetic"]
    assert all(d["controllable"] and d["state"] == "IDLE" for d in scene["drivers"])
    path, _ = book(fleet, scene)
    call(fleet, path + "/tick", role="OTHER", status=404)
    scene = call(fleet, path + "/tick")
    offered = next(d for d in scene["drivers"] if d["state"] == "OFFERED")
    order = scene["orders"][0]
    assert order["status"] == "OFFERED" and offered["cost"] is not None
    body = {
        "driver_id": offered["id"],
        "order_id": order["id"],
        "expected_version": order["version"],
        "action": "REJECT",
    }
    scene = call(fleet, path + "/respond", body)
    assert scene["orders"][0]["status"] == "DISPATCHING"
    scene = call(fleet, path + "/tick")
    winner = next(d for d in scene["drivers"] if d["state"] == "OFFERED")
    assert winner["id"] != offered["id"]
    order = scene["orders"][0]
    body = {
        "driver_id": winner["id"],
        "order_id": order["id"],
        "expected_version": order["version"],
        "action": "ACCEPT",
    }
    key = uuid4().hex
    scene = call(fleet, path + "/respond", body, key=key)
    replay = call(fleet, path + "/respond", body, key=key)
    assert scene["orders"][0]["status"] == replay["orders"][0]["status"] == "ACCEPTED"
    assert scene["orders"][0]["driver"]["id"] == winner["id"]
    assert call(fleet, path + "/mode", {"mode": "HALL"}, status=409) is None


def test_hall_no_background_dispatch_one_winner_and_driver_join(fleet):
    scene = create(fleet, "HALL")
    path, order = book(fleet, scene)
    # The normal worker cannot consume a hall scene.
    with SessionLocal() as db:
        assert not DispatchService.propose(db, datetime.now(UTC)).suggestions
    scene = call(fleet, path + "/tick")
    assert scene["orders"][0]["status"] == "DISPATCHING"
    call(
        fleet,
        "/orders/" + order["id"] + "/accept",
        {"expected_version": order["version"]},
        role="DRIVER",
        status=404,
    )
    scene = call(fleet, "/city/join", {"scenario_id": scene["id"]}, role="DRIVER")
    real = next(d for d in scene["drivers"] if not d["simulated"])
    assert real["controllable"]
    assert not next(d for d in scene["drivers"] if d["simulated"])["controllable"]
    call(fleet, path + "/preference", {"mode": "HALL"}, status=403)
    scene = call(fleet, path + "/preference", {"mode": "HALL"}, role="DRIVER")
    assert next(d for d in scene["drivers"] if d["id"] == real["id"])["preference"] == "HALL"
    scene = call(
        fleet,
        path + "/respond",
        {
            "driver_id": real["id"],
            "order_id": order["id"],
            "expected_version": order["version"],
            "action": "ACCEPT",
        },
        role="DRIVER",
    )
    assert scene["orders"][0]["driver"]["id"] == real["id"]
    call(fleet, path + "/preference", {"mode": "PLATFORM"}, role="DRIVER", status=409)
    other = next(d for d in scene["drivers"] if d["simulated"])
    call(
        fleet,
        path + "/respond",
        {
            "driver_id": other["id"],
            "order_id": order["id"],
            "expected_version": order["version"],
            "action": "ACCEPT",
        },
        status=409,
    )
    current = scene["orders"][0]
    call(
        fleet,
        "/orders/" + current["id"] + "/cancel",
        {"expected_version": current["version"], "reason": "验证收车与场景恢复"},
    )
    call(fleet, "/drivers/me/online", {"online": False}, role="DRIVER")
    scene = call(fleet, path + "/tick")
    assert next(d for d in scene["drivers"] if d["id"] == real["id"])["state"] == "OFFLINE"


def test_offer_timeout_rematches_without_reusing_timed_out_driver(fleet):
    scene = create(fleet)
    path, _ = book(fleet, scene)
    scene = call(fleet, path + "/tick")
    first = next(d for d in scene["drivers"] if d["state"] == "OFFERED")
    with SessionLocal.begin() as db:
        db.scalar(select(DispatchOffer).where(DispatchOffer.status == "PENDING")).deadline = (
            datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        )
    scene = call(fleet, path + "/tick")
    winner = next(d for d in scene["drivers"] if d["state"] == "OFFERED")
    assert winner["id"] != first["id"]
    assert any(e["event"] == "OFFER_TIMEOUT" for e in scene["orders"][0]["status_history"])


def test_city_coordinates_quote_isolation_and_manual_points(fleet):
    scene = create(fleet)
    path = "/city/scenarios/" + scene["id"]
    body = {
        "origin": {
            "name": "手选上车点",
            "longitude": 120.15621,
            "latitude": 30.27512,
            "coord_system": "GCJ02",
        },
        "destination": scene["stops"][2],
        "vehicle_type_id": scene["vehicle_type_id"],
        "departure_at": datetime.now(UTC).isoformat(),
    }
    quote = call(fleet, path + "/quotes", body, status=201)
    assert quote["simulated"] and quote["origin"]["name"] == "手选上车点"
    assert quote["route"]["network_version"] == scene["network_version"]
    # Default quote service still uses the campus network after a city is created.
    from test_d03_orders import quote as default_quote

    assert default_quote(fleet)["route"]["network_version"] == "campus-demo-v1"
    body["origin"]["longitude"] = 116.4
    call(fleet, path + "/quotes", body, status=422)
    call(
        fleet,
        "/city/scenarios",
        {"city": "错误坐标", "center": {"longitude": 120.1, "latitude": 30.2, "coord_system": "WGS84"}},
        status=422,
    )


def test_real_driving_quote_freezes_geometry_eta_fare_and_order(fleet, monkeypatch):
    from pydantic import SecretStr

    from app.core.config import settings
    from app.core.http import BusinessError
    from app.integrations.amap import service as amap
    from app.integrations.amap.schemas import ReferenceDriving

    scene = create(fleet)
    path = "/city/scenarios/" + scene["id"]
    body = {
        "origin": dict(scene["stops"][4], name="真实上车地址", node_id=None),
        "destination": {
            "longitude": 121.1,
            "latitude": 30.5,
            "coord_system": "GCJ02",
            "name": "跨城真实终点",
        },
        "vehicle_type_id": scene["vehicle_type_id"],
        "departure_at": datetime.now(UTC).isoformat(),
    }
    monkeypatch.setattr(settings, "amap_web_service_key", SecretStr("test-only"))
    geometry = [
        {k: p[k] for k in ("longitude", "latitude", "coord_system")}
        for p in (body["origin"], body["destination"])
    ]
    monkeypatch.setattr(
        amap,
        "driving",
        lambda *_: ReferenceDriving(
            source="AMAP",
            polyline=geometry,
            distance_m=45678,
            duration_s=3600,
            updated_at=datetime.now(UTC),
        ),
    )
    quoted = call(fleet, path + "/quotes", body, status=201)
    assert quoted["route"]["source"] == "AMAP"
    assert quoted["route"]["polyline"] == geometry
    assert quoted["route"]["distance_m"] == 45678
    assert quoted["service_eta"]["method"] == "AMAP"
    assert quoted["service_eta"]["duration_s"] == 3600
    assert quoted["origin"]["name"] == "真实上车地址"
    order = call(
        fleet, path + "/orders", {"quote_id": quoted["quote_id"], "type": "IMMEDIATE"}, status=201
    )
    assert order["service_route"] == quoted["route"]
    assert order["service_eta"] == quoted["service_eta"]
    assert order["estimated_fare"] == quoted["fare"]["total"]
    assert order["destination"]["name"] == "跨城真实终点"

    def unavailable(*_):
        raise BusinessError(503, "MAP_UNAVAILABLE", "provider unavailable")

    monkeypatch.setattr(amap, "driving", unavailable)
    with SessionLocal() as db:
        before = db.query(RouteQuote).count()
    call(fleet, path + "/quotes", body, status=503)
    with SessionLocal() as db:
        assert db.query(RouteQuote).count() == before


def test_driver_preference_controls_matching_without_passenger_choice(fleet):
    scene = create(fleet, "HALL")  # Simulated drivers stay out of matching.
    path = "/city/scenarios/" + scene["id"]
    scene = call(fleet, "/city/join", {"scenario_id": scene["id"]}, role="DRIVER")
    real = next(d for d in scene["drivers"] if not d["simulated"])
    call(fleet, path + "/preference", {"mode": "HALL"}, role="DRIVER")
    _, order = book(fleet, scene)
    scene = call(fleet, path + "/tick")
    assert scene["orders"][0]["status"] == "DISPATCHING"
    call(fleet, path + "/preference", {"mode": "PLATFORM"}, role="DRIVER")
    scene = call(fleet, path + "/tick")
    assert next(d for d in scene["drivers"] if d["state"] == "OFFERED")["id"] == real["id"]
    assert scene["orders"][0]["id"] == order["id"]


def test_vehicle_quotes_include_real_coupon_and_automatic_acceptance(fleet):
    from decimal import Decimal

    scene = create(fleet)
    path = "/city/scenarios/" + scene["id"]
    scene = call(fleet, path + "/automatic", {"automatic": True})
    assert len(scene["vehicle_type_ids"]) == 3
    for kind in scene["vehicle_type_ids"]:
        assert any(d["vehicle_type_id"] == kind for d in scene["drivers"]) or len(scene["drivers"]) < 6
        body = {
            "origin": scene["stops"][4],
            "destination": scene["stops"][2],
            "vehicle_type_id": kind,
            "departure_at": datetime.now(UTC).isoformat(),
        }
        gross = call(fleet, path + "/quotes", body, status=201)
        coupons = client.get(
            API + "/promotions",
            params={
                "vehicle_type_id": kind,
                "fare": gross["fare"]["total"],
                "departure_at": body["departure_at"],
            },
            headers=fleet["PASSENGER"],
        ).json()["data"]
        assert coupons
        quote = call(
            fleet,
            path + "/quotes",
            dict(body, promotion_version_id=coupons[0]["promotion_version_id"]),
            status=201,
        )
        assert Decimal(quote["fare"]["total"]) + Decimal(quote["fare"]["discount"]) == Decimal(
            gross["fare"]["total"]
        )
        assert quote["fare"]["discount"] == "3.00"
        if kind != scene["vehicle_type_id"]:
            continue
        order = call(
            fleet, path + "/orders", {"quote_id": quote["quote_id"], "type": "IMMEDIATE"}, status=201
        )
        assert order["estimated_fare"] == quote["fare"]["total"]
        scene = call(fleet, path + "/tick")
        with SessionLocal.begin() as db:
            db.scalar(select(DispatchOffer).where(DispatchOffer.status == "PENDING")).created_at = (
                datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=6)
            )
        scene = call(fleet, path + "/tick")
        assert scene["orders"][0]["status"] == "ACCEPTED"
        order = scene["orders"][0]
        call(
            fleet,
            "/orders/" + order["id"] + "/cancel",
            {"expected_version": order["version"], "reason": "优惠订单测试结束"},
        )
