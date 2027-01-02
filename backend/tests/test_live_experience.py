"""Live guidance, persistent places and order messages use real auth and ownership."""

from datetime import UTC, datetime, timedelta
from unittest.mock import Mock
from uuid import uuid4

import pytest
from pydantic import SecretStr
from sqlalchemy import delete, select
from test_d03_orders import API, actors, client, command, create  # noqa: F401

from app.core.config import settings
from app.core.http import BusinessError
from app.db.session import SessionLocal
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import ReferenceDriving
from app.modules.driver.models import DriverLocation, DriverProfile
from app.modules.intelligent.models import RoadEdge, RoadNetwork, RoadNode
from app.modules.order.dispatch import DispatchService
from app.modules.order.models import OrderMessage, RideOrder
from app.modules.passenger.models import SavedPlace


@pytest.fixture
def registry_cleanup():
    yield
    with SessionLocal.begin() as db:
        identity = db.scalar(select(RoadNetwork.id).where(RoadNetwork.version_tag == "amap-driving-v1"))
        if identity:
            db.execute(delete(RoadNode).where(RoadNode.network_id == identity))
            db.execute(delete(RoadNetwork).where(RoadNetwork.id == identity))


@pytest.fixture
def people(registry_cleanup, actors):  # noqa: F811
    yield actors
    with SessionLocal.begin() as db:
        db.execute(delete(OrderMessage))
        db.execute(delete(SavedPlace))
        db.execute(delete(DriverLocation))
        db.get(DriverProfile, actors["ids"][2]).dispatch_preference = "BOTH"


def location(people, order, *, age=0, scoped=True, longitude=117.1):
    with SessionLocal.begin() as db:
        row = db.get(DriverLocation, people["ids"][2])
        if row is None:
            row = DriverLocation(driver_id=people["ids"][2])
            db.add(row)
        row.order_id = int(order["id"]) if scoped else None
        row.longitude, row.latitude = longitude, 39.1
        row.source, row.coord_system = "REAL", "GCJ02"
        row.collected_at = row.received_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(
            seconds=age
        )


def accepted(people):
    order = create(people).json()["data"]
    response = command(people, order, "accept")
    assert response.status_code == 200, response.text
    return response.json()["data"]


def provider(monkeypatch):
    monkeypatch.setattr(settings, "amap_web_service_key", SecretStr("test-provider"))
    stub = Mock(
        side_effect=lambda a, b, **kwargs: ReferenceDriving(
            source="AMAP",
            polyline=[a.model_dump(), b.model_dump()],
            distance_m=1350,
            duration_s=240,
            updated_at=datetime.now(UTC),
        )
    )
    monkeypatch.setattr(amap, "driving", stub)
    return stub


def test_saved_places_upsert_and_owner_scope(people):
    body = {
        "label": "家",
        "city": "天津",
        "place": {"name": "测试上车点", "longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02"},
    }
    first = client.post(API + "/me/places", headers=people["PASSENGER"], json=body)
    assert first.status_code == 200, first.text
    identity = first.json()["data"]["id"]
    body["place"]["name"] = "新家"
    second = client.post(API + "/me/places", headers=people["PASSENGER"], json=body)
    assert second.json()["data"]["id"] == identity
    assert second.json()["data"]["place"]["name"] == "新家"
    assert len(client.get(API + "/me/places", headers=people["PASSENGER"]).json()["data"]) == 1
    assert client.get(API + "/me/places", headers=people["OTHER"]).json()["data"] == []
    assert client.delete(API + "/me/places/" + identity, headers=people["OTHER"]).status_code == 404
    assert client.get(API + "/me/places", headers=people["DRIVER"]).status_code == 403
    assert client.get(API + "/me/places").status_code == 401
    body["label"] = " "
    assert client.post(API + "/me/places", headers=people["PASSENGER"], json=body).status_code == 422
    assert client.delete(API + "/me/places/" + identity, headers=people["PASSENGER"]).status_code == 200


def test_message_replay_conflict_scope_and_terminal_read_only(people):
    order = accepted(people)
    path = API + "/orders/" + order["id"] + "/messages"
    headers = people["PASSENGER"] | {"Idempotency-Key": uuid4().hex}
    first = client.post(path, headers=headers, json={"content": "请在东门等候"})
    assert first.status_code == 200, first.text
    assert (
        client.post(path, headers=headers, json={"content": "请在东门等候"}).json()["data"]["id"]
        == first.json()["data"]["id"]
    )
    assert client.post(path, headers=headers, json={"content": "改为西门"}).status_code == 409
    assert client.get(path, headers=people["OTHER"]).status_code == 404
    assert client.get(path, headers=people["ADMIN"]).status_code == 403
    assert (
        client.post(
            path, headers=people["DRIVER"] | {"Idempotency-Key": uuid4().hex}, json={"content": "收到"}
        ).status_code
        == 200
    )
    read = client.get(path, headers=people["DRIVER"]).json()["data"]
    assert len(read) == 2 and not read[0]["mine"] and read[1]["mine"]
    assert (
        client.get(path, headers=people["PASSENGER"], params={"after": read[-1]["id"]}).json()["data"]
        == []
    )
    assert (
        client.post(
            path, headers=people["DRIVER"] | {"Idempotency-Key": uuid4().hex}, json={"content": " "}
        ).status_code
        == 422
    )
    cancelled = command(people, order, "cancel", reason="测试结束")
    assert cancelled.status_code == 200, cancelled.text
    assert (
        client.post(
            path, headers=people["DRIVER"] | {"Idempotency-Key": uuid4().hex}, json={"content": "新消息"}
        ).status_code
        == 409
    )
    assert len(client.get(path, headers=people["PASSENGER"]).json()["data"]) == 2
    assert client.post(path, headers=headers, json={"content": "请在东门等候"}).status_code == 200


def test_guidance_fresh_pickup_service_and_stale_locations(people, monkeypatch):
    order = accepted(people)
    path = API + "/orders/" + order["id"] + "/guidance"
    stub = provider(monkeypatch)
    assert client.get(path, headers=people["OTHER"]).status_code == 404
    no_position = client.get(path, headers=people["PASSENGER"]).json()["data"]
    assert no_position["stale"] and no_position["eta"] is None
    stub.assert_not_called()
    location(people, order)
    current = client.get(path, headers=people["PASSENGER"]).json()["data"]
    assert current["stage"] == "PICKUP" and current["eta"]["segment_type"] == "PICKUP"
    assert current["route"]["source"] == "AMAP" and current["position_source"] == "REAL"
    assert current["eta"]["duration_s"] == 240
    assert current["delivery_eta"]["duration_s"] == 480
    pickup_call, service_call = stub.call_args_list
    assert pickup_call.args[1] == service_call.args[0]
    assert service_call.args[1].longitude == order["destination"]["longitude"]
    assert all(call.kwargs["avoid_congestion"] for call in stub.call_args_list)
    with SessionLocal.begin() as db:
        db.get(RideOrder, int(order["id"])).status = "ARRIVED"
    arrived = client.get(path, headers=people["PASSENGER"]).json()["data"]
    assert arrived["eta"] is None and arrived["delivery_eta"]["duration_s"] == 240
    assert stub.call_args.args == service_call.args
    with SessionLocal.begin() as db:
        row = db.get(RideOrder, int(order["id"]))
        row.status = "IN_TRIP"
        row.started_at = datetime.now(UTC).replace(tzinfo=None)
    location(people, order, longitude=117.2)
    service = client.get(path, headers=people["DRIVER"]).json()["data"]
    assert service["stage"] == "SERVICE" and service["deviation_m"] > 200
    assert service["delivery_eta"] == service["eta"]
    assert "重新规划" in service["message"]
    calls = stub.call_count
    location(people, order, age=20)
    stale = client.get(path, headers=people["PASSENGER"]).json()["data"]
    assert stale["stale"] and stale["eta"] is None and stale["delivery_eta"] is None
    assert stub.call_count == calls
    location(people, order, scoped=False)
    assert client.get(path, headers=people["PASSENGER"]).json()["data"]["position"] is None


def test_delivery_prediction_follows_provider_and_preserves_pickup_on_partial_failure(
    people, monkeypatch
):
    order = accepted(people)
    location(people, order)
    stub = provider(monkeypatch)
    route = stub.side_effect
    durations = iter([90, 300, 85, 450, 80, None])

    def traffic(a, b, **kwargs):
        duration = next(durations)
        if duration is None:
            raise amap.unavailable()
        return route(a, b).model_copy(update={"duration_s": duration})

    stub.side_effect = traffic
    path = API + "/orders/" + order["id"] + "/guidance"
    results = [client.get(path, headers=people["PASSENGER"]).json()["data"] for _ in range(3)]
    assert [row["eta"]["duration_s"] for row in results] == [90, 85, 80]
    assert [row["delivery_eta"]["duration_s"] for row in results[:2]] == [390, 535]
    assert results[-1]["delivery_eta"] is None


def test_guidance_provider_failure_and_state_change_do_not_publish_old_eta(people, monkeypatch):
    order = accepted(people)
    location(people, order)
    path = API + "/orders/" + order["id"] + "/guidance"
    stub = provider(monkeypatch)
    stub.side_effect = BusinessError(503, "MAP_UNAVAILABLE", "offline")
    failed = client.get(path, headers=people["PASSENGER"])
    assert failed.status_code == 200 and failed.json()["data"]["eta"] is None

    def cancel_during_request(a, b, **kwargs):
        with SessionLocal.begin() as db:
            row = db.get(RideOrder, int(order["id"]))
            row.status = "CANCELLED"
            row.version += 1
        return ReferenceDriving(
            source="AMAP",
            polyline=[a.model_dump(), b.model_dump()],
            distance_m=100,
            duration_s=20,
            updated_at=datetime.now(UTC),
        )

    stub.side_effect = cancel_during_request
    changed = client.get(path, headers=people["PASSENGER"]).json()["data"]
    assert changed["status"] == "CANCELLED" and changed["eta"] is None and changed["route"] is None
    assert changed["position"] is None and changed["delivery_eta"] is None
    terminal = client.get(path, headers=people["PASSENGER"]).json()["data"]
    assert terminal["position"] is None and terminal["position_source"] is None


def test_dispatch_preference_is_owned_and_blocks_hall_and_direct_accept(people):
    path = API + "/drivers/me/dispatch-preference"
    assert client.get(path, headers=people["DRIVER"]).json()["data"]["mode"] == "BOTH"
    assert client.post(path, headers=people["PASSENGER"], json={"mode": "HALL"}).status_code == 403
    assert client.post(path, headers=people["DRIVER"], json={"mode": "PLATFORM"}).status_code == 200
    order = create(people).json()["data"]
    assert command(people, order, "accept").status_code == 409
    assert client.get(API + "/drivers/me/hall", headers=people["DRIVER"]).status_code == 409
    assert client.post(path, headers=people["DRIVER"], json={"mode": "HALL"}).status_code == 200
    assert command(people, order, "accept").status_code == 200
    assert client.post(path, headers=people["DRIVER"], json={"mode": "BOTH"}).status_code == 409
    assert client.post(path, headers=people["DRIVER"], json={"mode": "HALL"}).status_code == 200


def test_active_order_recovery_and_authorization(people):
    path = API + "/me/active-order"
    assert client.get(path, headers=people["PASSENGER"]).json()["data"] is None
    order = accepted(people)
    assert client.get(path, headers=people["PASSENGER"]).json()["data"]["id"] == order["id"]
    assert client.get(path, headers=people["OTHER"]).json()["data"] is None
    assert client.get(path, headers=people["DRIVER"]).status_code == 403


def test_latest_dropoff_uses_final_destination_only_after_arrival_this_session(people):
    path = API + "/me/latest-dropoff"
    order = accepted(people)
    headers = people["PASSENGER"]
    assert client.get(path, headers=headers).json()["data"] is None
    assert client.get(path, headers=people["DRIVER"]).status_code == 403
    with SessionLocal.begin() as db:
        row = db.get(RideOrder, int(order["id"]))
        row.status = "WAIT_PAYMENT"
        row.ended_at = datetime.now(UTC).replace(tzinfo=None)
        row.destination_change_json = {"destination": order["origin"], "route": order["service_route"]}
    expected = {"order_id": order["id"], "place": order["origin"]}
    assert client.get(path, headers=headers).json()["data"] == expected
    assert client.get(path, headers=people["OTHER"]).json()["data"] is None
    with SessionLocal.begin() as db:
        db.get(RideOrder, int(order["id"])).status = "COMPLETED"
    assert client.get(path, headers=headers).json()["data"] == expected
    with SessionLocal.begin() as db:
        db.get(RideOrder, int(order["id"])).ended_at -= timedelta(days=1)
    assert client.get(path, headers=headers).json()["data"] is None


def test_active_order_prefers_onboard_trip_to_newer_dispatch(people):
    from test_d06_scheduling import reservation

    onboard = accepted(people)
    later = reservation(people, datetime.now(UTC) + timedelta(days=1))
    assert later.status_code == 201, later.text
    with SessionLocal.begin() as db:
        db.get(RideOrder, int(onboard["id"])).status = "IN_TRIP"
        db.get(RideOrder, int(later.json()["data"]["id"])).status = "DISPATCHING"
    location(people, onboard)
    active = client.get(API + "/me/active-order", params={"mode": "ALL"}, headers=people["PASSENGER"])
    assert active.json()["data"]["id"] == onboard["id"]
    assert active.json()["data"]["position"]["longitude"] == 117.1


def test_admin_monitor_map_is_a_separate_authorized_surface(people, monkeypatch):
    monkeypatch.setattr(amap, "static_map", lambda *args: (b"image-data", "image/png"))
    params = {"longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02", "zoom": 15}
    path = API + "/admin/map/static-map"
    assert client.get(path, params=params).status_code == 401
    assert client.get(path, params=params, headers=people["PASSENGER"]).status_code == 403
    response = client.get(path, params=params, headers=people["ADMIN"])
    assert response.status_code == 200 and response.content == b"image-data"
    assert client.get(API + "/map/static-map", params=params, headers=people["ADMIN"]).status_code == 403


def test_regular_amap_quote_dispatch_handoff_and_no_fabricated_edges(people, monkeypatch):
    from app.modules.admin.models import VehicleType
    from app.modules.order.driving_quote import VERSION

    stub = provider(monkeypatch)
    with SessionLocal() as db:
        kind = db.scalar(select(VehicleType).filter_by(code="DEMO"))
        kind_id = str(kind.id)
    body = {
        "origin": {"name": "真实起点", "longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02"},
        "destination": {
            "name": "真实终点",
            "longitude": 117.12,
            "latitude": 39.13,
            "coord_system": "GCJ02",
        },
        "vehicle_type_id": kind_id,
        "departure_at": datetime.now(UTC).isoformat(),
    }
    quoted = client.post(API + "/quotes/driving", headers=people["PASSENGER"], json=body)
    assert quoted.status_code == 201, quoted.text
    quote = quoted.json()["data"]
    assert (
        not quote["simulated"]
        and quote["route"]["source"] == "AMAP"
        and quote["service_eta"]["method"] == "AMAP"
    )
    with SessionLocal() as db:
        network = db.scalar(select(RoadNetwork).filter_by(version_tag=VERSION))
        assert db.scalar(select(RoadEdge).where(RoadEdge.network_id == network.id)) is None
        assert len(db.scalars(select(RoadNode).where(RoadNode.network_id == network.id)).all()) == 2
    order = create(people, quote_id=quote["quote_id"]).json()["data"]
    location(people, order, scoped=False)
    with SessionLocal() as db:
        plan = DispatchService.propose(db, datetime.now(UTC))
        assert not db.in_transaction(), "Provider calls must release the SQL transaction"
        assert len(plan.suggestions) == 1
        assert plan.suggestions[0].pair.pickup_route.source == "AMAP"
        assert plan.suggestions[0].pair.pickup_eta.duration_s == 240
        outcomes = DispatchService.commit(db, plan, lambda: datetime.now(UTC).replace(tzinfo=None))
        assert len(outcomes) == 1
        assert plan.suggestions[0].audit()["eta_method"] == "AMAP"
    assert stub.call_count == 2


def test_regular_quote_provider_failure_has_no_synthetic_fallback(people, monkeypatch):
    stub = provider(monkeypatch)
    stub.side_effect = BusinessError(503, "MAP_UNAVAILABLE", "offline")
    from app.modules.admin.models import VehicleType

    with SessionLocal() as db:
        kind_id = str(db.scalar(select(VehicleType).filter_by(code="DEMO")).id)
    body = {
        "origin": {"name": "起点", "longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02"},
        "destination": {"name": "终点", "longitude": 117.2, "latitude": 39.2, "coord_system": "GCJ02"},
        "vehicle_type_id": kind_id,
        "departure_at": datetime.now(UTC).isoformat(),
    }
    response = client.post(API + "/quotes/driving", headers=people["PASSENGER"], json=body)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "MAP_UNAVAILABLE"


def test_real_location_upload_flows_to_actual_bill_not_provider_estimate(people, monkeypatch):
    from app.modules.driver import service as driver_service
    from app.modules.order import observation, service, trip

    moment = [datetime.now(UTC).replace(tzinfo=None)]
    for module in (driver_service, service, trip, observation):
        monkeypatch.setattr(module, "utcnow", lambda: moment[0])
    order = accepted(people)
    for action in ("arrive", "start"):
        fields = {}
        if action == "start":
            view = client.get(API + "/orders/" + order["id"], headers=people["PASSENGER"]).json()["data"]
            fields["boarding_code"] = view["boarding_code"]
        response = command(people, order, action, role="DRIVER", **fields)
        assert response.status_code == 200, response.text
        order = response.json()["data"]

    def upload(lng):
        response = client.post(
            API + "/drivers/me/locations",
            headers=people["DRIVER"],
            json={
                "longitude": lng,
                "latitude": 39.1,
                "coord_system": "GCJ02",
                "source": "REAL",
                "collected_at": moment[0].replace(tzinfo=UTC).isoformat(),
            },
        )
        assert response.status_code == 200, response.text
        assert response.json()["data"]["status"] == "ACCEPTED"

    upload(117.1)
    moment[0] += timedelta(seconds=10)
    upload(117.101)
    result = command(people, order, "end", role="DRIVER")
    assert result.status_code == 200, result.text
    ended = result.json()["data"]
    assert ended["status"] == "WAIT_PAYMENT" and ended["billing_status"] == "FROZEN"
    assert ended["observation_source"] == "REAL"
    assert 80 < ended["actual_distance_m"] < 90
    assert ended["actual_duration_s"] == 10
    assert ended["actual_fare"] is not None


def test_message_rate_limit(people):
    order = accepted(people)
    with SessionLocal.begin() as db:
        for n in range(30):
            db.add(
                OrderMessage(
                    order_id=int(order["id"]),
                    sender_id=people["ids"][0],
                    request_key=f"seed-{n}",
                    content="消息",
                    created_at=datetime.now(UTC).replace(tzinfo=None),
                )
            )
    response = client.post(
        API + "/orders/" + order["id"] + "/messages",
        headers=people["PASSENGER"] | {"Idempotency-Key": uuid4().hex},
        json={"content": "第31条"},
    )
    assert response.status_code == 429
