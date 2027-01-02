"""D03 HTTP, persisted transaction, replay and role/ownership integration."""

from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from app.db.session import SessionLocal
from app.main import app
from app.modules.admin.models import VehicleType
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.auth.service import digest
from app.modules.driver.models import DriverProfile, Vehicle
from app.modules.intelligent.models import RouteQuote
from app.modules.order import service
from app.modules.order.models import (
    DispatchOffer,
    OrderStatusLog,
    OutboxEvent,
    RequestDedup,
    RideOrder,
    TripSample,
)
from app.modules.order.schemas import OrderDTO

API = "/api/v1"
client = TestClient(app)


def headers(role):
    # D03 exercises real bearer resolution without spending A04's shared login quota.
    with SessionLocal.begin() as db:
        account = db.scalar(select(UserAccount).filter_by(role=role))
        token = uuid4().hex
        db.add(
            AuthSession(
                account_id=account.id,
                session_version=account.session_version,
                token_digest=digest(token),
                expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            )
        )
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def actors():
    with SessionLocal() as db:
        passenger = db.scalar(select(UserAccount).filter_by(phone="19900000001"))
        driver_account = db.scalar(select(UserAccount).filter_by(phone="19900000002"))
        profile = db.scalar(select(DriverProfile).filter_by(account_id=driver_account.id))
        vehicle = db.scalar(select(Vehicle).filter_by(driver_id=profile.id))
        before = (profile.online, profile.active_vehicle_id, profile.busy_order_id, profile.version)
        profile.online, profile.active_vehicle_id = True, vehicle.id
        db.commit()
        ids = passenger.id, driver_account.id, profile.id, vehicle.id
    result = {role: headers(role) for role in ("PASSENGER", "DRIVER", "ADMIN")}
    # Separate account without passwords/login side effects for ownership tests.
    with SessionLocal() as db:
        other = UserAccount(
            phone="19803000001",
            password_hash="test-only",
            role="PASSENGER",
            display_name="D03 other",
            identity_status="PENDING",
        )
        db.add(other)
        db.flush()
        token = uuid4().hex
        db.add(
            AuthSession(
                account_id=other.id,
                session_version=0,
                token_digest=digest(token),
                expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            )
        )
        db.commit()
        other_id = other.id
    result["OTHER"] = {"Authorization": "Bearer " + token}
    result["ids"] = ids
    yield result
    with SessionLocal.begin() as db:
        db.execute(
            update(DriverProfile)
            .where(DriverProfile.id == ids[2])
            .values(
                online=before[0],
                active_vehicle_id=before[1],
                busy_order_id=None,
                pending_offer_id=None,
                version=before[3],
            )
        )
        db.execute(delete(OutboxEvent))
        db.execute(delete(OrderStatusLog))
        db.execute(delete(DispatchOffer))
        db.execute(delete(TripSample))
        db.execute(delete(RideOrder))
        db.execute(delete(RouteQuote))
        db.execute(delete(RequestDedup).where(RequestDedup.action.like("order.%")))
        tokens = [value["Authorization"].split()[1] for role, value in result.items() if role != "ids"]
        db.execute(delete(AuthSession).where(AuthSession.token_digest.in_([digest(t) for t in tokens])))
        db.execute(delete(UserAccount).where(UserAccount.id == other_id))


def quote(actors, *, departure=None, owner="PASSENGER"):
    with SessionLocal() as db:
        kind = db.scalar(select(VehicleType).filter_by(code="DEMO"))
    response = client.post(
        API + "/quotes",
        headers=actors[owner],
        json={
            "origin": {"name": "北门", "longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02"},
            "destination": {
                "name": "体育馆",
                "longitude": 117.108,
                "latitude": 39.1,
                "coord_system": "GCJ02",
            },
            "vehicle_type_id": str(kind.id),
            "departure_at": departure or datetime.now(UTC).isoformat(),
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["data"]


def create(actors, *, key=None, quote_id=None, owner="PASSENGER"):
    body = {"quote_id": quote_id or quote(actors, owner=owner)["quote_id"], "type": "IMMEDIATE"}
    return client.post(
        API + "/orders", headers=actors[owner] | {"Idempotency-Key": key or uuid4().hex}, json=body
    )


def command(actors, order, action, *, role=None, key=None, version=None, **fields):
    role = role or ("DRIVER" if action == "accept" else "PASSENGER")
    return client.post(
        API + f"/orders/{order['id']}/{action}",
        headers=actors[role] | {"Idempotency-Key": key or uuid4().hex},
        json={"expected_version": order["version"] if version is None else version, **fields},
    )


def counts():
    with SessionLocal() as db:
        return tuple(
            db.scalar(select(func.count(model.id)))
            for model in (RideOrder, OrderStatusLog, OutboxEvent, RequestDedup)
        )


def test_create_accept_cancel_snapshots_history_and_release(actors):
    q = quote(actors)
    created = create(actors, quote_id=q["quote_id"])
    assert created.status_code == 201, created.text
    order = OrderDTO.model_validate(created.json()["data"]).model_dump(mode="json")
    assert order["status"] == "DISPATCHING" and order["version"] == 1
    assert order["estimated_fare"] == "8.00" and order["actual_fare"] is None
    assert order["service_route"] == q["route"] and order["simulated"]
    assert [e["event"] for e in order["status_history"]] == ["CREATE"]
    accepted = command(actors, order, "accept")
    assert accepted.status_code == 200, accepted.text
    order = accepted.json()["data"]
    assert order["status"] == "ACCEPTED" and order["version"] == 2
    assert order["driver"]["phone_masked"] == "199****0002"
    assert [e["event"] for e in order["status_history"]] == ["CREATE", "ACCEPT"]
    with SessionLocal() as db:
        assert db.get(DriverProfile, actors["ids"][2]).busy_order_id == int(order["id"])
        row = db.get(RideOrder, int(order["id"]))
        assert row.active_driver_id == actors["ids"][2]
        assert row.active_passenger_id == actors["ids"][0]
    cancelled = command(actors, order, "cancel", reason="计划改变")
    assert cancelled.status_code == 200, cancelled.text
    order = cancelled.json()["data"]
    assert order["status"] == "CANCELLED" and order["version"] == 3
    assert order["cancel_reason"] == "计划改变" and order["driver"] is not None
    with SessionLocal() as db:
        row = db.get(RideOrder, int(order["id"]))
        assert row.active_driver_id is None and row.active_passenger_id is None
        assert db.get(DriverProfile, actors["ids"][2]).busy_order_id is None
        assert len(db.scalars(select(OutboxEvent).filter_by(aggregate_id=row.id)).all()) == 3
    assert create(actors).status_code == 201


def test_replay_before_version_validation_preserves_original_snapshot(actors):
    key = uuid4().hex
    q = quote(actors)
    first = create(actors, quote_id=q["quote_id"], key=key)
    order = first.json()["data"]
    accepted = command(actors, order, "accept", key="accept-first")
    assert accepted.status_code == 200, accepted.text
    after = counts()
    again = create(actors, quote_id=q["quote_id"], key=key)
    assert again.status_code == 201 and again.json()["data"] == order
    assert again.json()["trace_id"] != first.json()["trace_id"]
    repeat = command(actors, order, "accept", key="accept-first")
    assert repeat.status_code == 200 and repeat.json()["data"] == accepted.json()["data"]
    assert counts() == after
    different = command(actors, order, "accept", key="accept-first", version=999)
    assert different.status_code == 409 and different.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    cancelled = command(actors, accepted.json()["data"], "cancel", key="cancel-first", reason="取消")
    repeat = command(actors, accepted.json()["data"], "cancel", key="cancel-first", reason="取消")
    assert repeat.status_code == 200 and repeat.json()["data"] == cancelled.json()["data"]


def test_list_detail_authorization_and_time_filters(actors):
    order = create(actors).json()["data"]
    path = API + "/orders/" + order["id"]
    assert client.get(path, headers=actors["OTHER"]).status_code == 404
    assert client.get(path, headers=actors["DRIVER"]).status_code == 404
    assert client.get(path, headers=actors["ADMIN"]).json()["data"] == order
    assert client.get(path, headers=actors["PASSENGER"]).json()["data"] == order
    assert client.get(API + "/orders/18446744073709551616", headers=actors["ADMIN"]).status_code == 404
    for role, total in (("PASSENGER", 1), ("OTHER", 0), ("DRIVER", 0)):
        assert client.get(API + "/orders", headers=actors[role]).json()["data"]["total"] == total
    accepted = command(actors, order, "accept").json()["data"]
    assert client.get(path, headers=actors["DRIVER"]).json()["data"] == accepted
    h = actors["PASSENGER"]
    moment = datetime.fromisoformat(order["created_at"])
    assert (
        client.get(API + "/orders", headers=h, params={"from": moment.isoformat()}).json()["data"][
            "total"
        ]
        == 1
    )
    assert (
        client.get(API + "/orders", headers=h, params={"to": moment.isoformat()}).json()["data"]["total"]
        == 0
    )
    assert (
        client.get(API + "/orders", headers=h, params={"status": "CANCELLED"}).json()["data"]["total"]
        == 0
    )
    assert (
        client.get(API + "/orders", headers=h, params={"order_type": "RESERVATION"}).json()["data"][
            "total"
        ]
        == 0
    )
    assert (
        client.get(
            API + "/orders", headers=h, params={"from": moment.isoformat(), "to": moment.isoformat()}
        ).status_code
        == 422
    )
    assert client.get(API + "/orders?from=2027-01-01T00:00:00", headers=h).status_code == 422


def test_roles_invalid_keys_and_unknown_resources(actors):
    q = quote(actors)
    body = {"quote_id": q["quote_id"], "type": "IMMEDIATE"}
    assert client.post(API + "/orders", json=body).status_code == 401
    assert client.post(API + "/orders", json=body, headers=actors["PASSENGER"]).status_code == 422
    for key in ("with space", "x" * 101, "中文"):
        # Headers must be ASCII; non-ASCII validation is covered by D01 schema tests.
        if not key.isascii():
            continue
        assert (
            client.post(
                API + "/orders", json=body, headers=actors["PASSENGER"] | {"Idempotency-Key": key}
            ).status_code
            == 422
        )
    for role in ("DRIVER", "ADMIN"):
        assert (
            client.post(
                API + "/orders", json=body, headers=actors[role] | {"Idempotency-Key": "new"}
            ).status_code
            == 403
        )
    assert create(actors, quote_id="9999999").status_code == 404
    assert create(actors, quote_id=q["quote_id"], owner="OTHER").status_code == 404
    order = create(actors, quote_id=q["quote_id"]).json()["data"]
    assert command(actors, order, "accept", role="PASSENGER").status_code == 403
    assert command(actors, order, "cancel", role="DRIVER", reason="越权").status_code == 403
    assert command(actors, order, "cancel", role="OTHER", reason="越权").status_code == 404
    assert command(actors, order, "cancel", version=0, reason="旧版本").status_code == 409
    assert command(actors, order, "cancel", role="ADMIN", reason="运营取消").status_code == 200
    response = command(actors, order, "accept")
    assert response.status_code == 409 and response.json()["error"]["details"]["version"] == 2


@pytest.mark.parametrize("case", ["expiry", "pricing", "vehicle", "future", "reservation"])
def test_invalid_quote_or_type_leaves_no_order_or_dedup(actors, case):
    q = quote(
        actors,
        departure=(datetime.now(UTC) + timedelta(hours=1)).isoformat() if case == "future" else None,
    )
    original = None
    with SessionLocal.begin() as db:
        row = db.get(RouteQuote, int(q["quote_id"]))
        if case == "expiry":
            row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
        elif case == "pricing":
            row.locations_json = row.locations_json | {
                "pricing": row.locations_json["pricing"] | {"base_fare": "0"}
            }
        elif case == "vehicle":
            kind = db.get(VehicleType, int(q["vehicle_type_id"]))
            original = kind.enabled
            kind.enabled = False
    try:
        before = counts()
        body = {"quote_id": q["quote_id"], "type": "IMMEDIATE"}
        if case == "reservation":
            body |= {
                "type": "RESERVATION",
                "appointment_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            }
        response = client.post(
            API + "/orders", json=body, headers=actors["PASSENGER"] | {"Idempotency-Key": case}
        )
        assert response.status_code in (409, 422), response.text
        assert counts() == before
    finally:
        if original is not None:
            with SessionLocal.begin() as db:
                db.get(VehicleType, int(q["vehicle_type_id"])).enabled = original


def test_duplicate_active_and_driver_busy_and_expired_accept(actors):
    order = create(actors).json()["data"]
    duplicate = create(actors)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "ACTIVE_ORDER_EXISTS"
    accepted = command(actors, order, "accept")
    assert accepted.status_code == 200, accepted.text
    other = create(actors, owner="OTHER").json()["data"]
    busy = command(actors, other, "accept")
    assert busy.status_code == 409 and busy.json()["error"]["code"] == "DRIVER_BUSY"
    command(actors, accepted.json()["data"], "cancel", reason="释放")
    with SessionLocal.begin() as db:
        db.get(RideOrder, int(other["id"])).accept_deadline = datetime.now(UTC).replace(
            tzinfo=None
        ) - timedelta(seconds=1)
    assert command(actors, other, "accept").status_code == 409


@pytest.mark.parametrize(
    "field,value", [("online", False), ("qualification_status", "PENDING"), ("active_vehicle_id", None)]
)
def test_eligibility_rechecked_inside_command(actors, field, value):
    order = create(actors).json()["data"]
    with SessionLocal.begin() as db:
        profile = db.get(DriverProfile, actors["ids"][2])
        original = getattr(profile, field)
        setattr(profile, field, value)
    try:
        before = counts()
        response = command(actors, order, "accept")
        assert response.status_code == 409, response.text
        assert counts() == before
    finally:
        with SessionLocal.begin() as db:
            setattr(db.get(DriverProfile, actors["ids"][2]), field, original)


def test_injected_event_failure_rolls_back_order_driver_and_claim(actors, monkeypatch):
    order = create(actors).json()["data"]
    before = counts()
    real_emit = service.emit

    def fail(*args, **kwargs):
        real_emit(*args, **kwargs)
        raise RuntimeError("injected transaction failure")

    monkeypatch.setattr(service, "emit", fail)
    with TestClient(app, raise_server_exceptions=False) as failing:
        response = failing.post(
            API + f"/orders/{order['id']}/accept",
            json={"expected_version": 1},
            headers=actors["DRIVER"] | {"Idempotency-Key": "rollback"},
        )
        assert response.status_code == 500
    assert counts() == before
    with SessionLocal() as db:
        assert db.get(DriverProfile, actors["ids"][2]).busy_order_id is None
        assert db.get(RideOrder, int(order["id"])).status == "DISPATCHING"
    monkeypatch.setattr(service, "emit", real_emit)
    assert command(actors, order, "accept", key="rollback").status_code == 200


def test_cancel_after_start_refused_and_pending_payment_blocks_new_immediate(actors):
    order = create(actors).json()["data"]
    command(actors, order, "accept")
    with SessionLocal.begin() as db:
        row = db.get(RideOrder, int(order["id"]))
        row.status = "IN_TRIP"
    response = command(actors, order | {"version": 2}, "cancel", reason="不能普通取消")
    assert response.status_code == 409
    with SessionLocal.begin() as db:
        db.get(RideOrder, int(order["id"])).status = "WAIT_PAYMENT"
    assert create(actors).json()["error"]["code"] == "ACTIVE_ORDER_EXISTS"


@pytest.mark.parametrize("case", ["accept", "cancel", "expired", "wrong_id", "wrong_driver"])
def test_existing_offer_accept_and_cancel_use_same_occupancy_transaction(actors, case):
    order = create(actors).json()["data"]
    with SessionLocal.begin() as db:
        row = db.get(RideOrder, int(order["id"]))
        row.status = "OFFERED"
        offer = DispatchOffer(
            order_id=row.id,
            driver_id=actors["ids"][2],
            round_no=1,
            deadline=datetime.now(UTC).replace(tzinfo=None)
            + timedelta(seconds=-1 if case == "expired" else 30),
            algorithm_version="test",
            cost_json={},
        )
        db.add(offer)
        db.flush()
        offer_id = str(offer.id)
        db.get(DriverProfile, actors["ids"][2]).pending_offer_id = offer.id
    if case == "cancel":
        response = command(actors, order, "cancel", reason="取消指派中订单")
        assert response.status_code == 200, response.text
        expected = "CANCELLED"
    else:
        if case == "wrong_driver":
            with SessionLocal.begin() as db:
                db.get(DriverProfile, actors["ids"][2]).pending_offer_id = None
        response = command(
            actors, order, "accept", offer_id="999999" if case == "wrong_id" else offer_id
        )
        if case != "accept":
            assert response.status_code == 409, response.text
            with SessionLocal() as db:
                assert db.get(DispatchOffer, int(offer_id)).status == "PENDING"
                assert db.get(RideOrder, int(order["id"])).status == "OFFERED"
            return
        assert response.status_code == 200, response.text
        expected = "ACCEPTED"
    with SessionLocal() as db:
        assert db.get(DispatchOffer, int(offer_id)).status == expected
        profile = db.get(DriverProfile, actors["ids"][2])
        assert profile.pending_offer_id is None
        assert profile.busy_order_id == (int(order["id"]) if expected == "ACCEPTED" else None)


def test_existing_processing_request_is_not_success_and_target_is_in_digest(actors):
    from app.modules.order.policies import payload_digest

    order = create(actors).json()["data"]
    with SessionLocal.begin() as db:
        db.add(
            RequestDedup(
                account_scope=str(actors["ids"][1]),
                action="order.accept",
                request_key="processing",
                status="PROCESSING",
                payload_digest=payload_digest(
                    {"order_id": order["id"], "body": {"expected_version": 1, "offer_id": None}}
                ),
                expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(days=1),
            )
        )
    response = command(actors, order, "accept", key="processing")
    assert response.status_code == 409 and response.json()["error"]["code"] == "REQUEST_IN_PROGRESS"
    accepted = command(actors, order, "accept", key="target-key")
    assert accepted.status_code == 200, accepted.text
    other = create(actors, owner="OTHER").json()["data"]
    response = command(actors, other, "accept", key="target-key")
    assert response.status_code == 409 and response.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"


def test_generated_occupancy_constraints_protect_direct_writes(actors):
    from sqlalchemy.exc import IntegrityError

    order = create(actors).json()["data"]
    command(actors, order, "accept")
    other = create(actors, owner="OTHER").json()["data"]
    with SessionLocal() as db:
        db.get(RideOrder, int(other["id"])).passenger_id = actors["ids"][0]
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
        row = db.get(RideOrder, int(other["id"]))
        row.driver_id, row.vehicle_id, row.status = actors["ids"][2], actors["ids"][3], "ACCEPTED"
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_disabled_type_and_identity_are_rechecked_at_accept(actors):
    order = create(actors).json()["data"]
    with SessionLocal.begin() as db:
        kind = db.get(VehicleType, int(order["vehicle_type_id"]))
        kind.enabled = False
    try:
        assert command(actors, order, "accept").status_code == 409
    finally:
        with SessionLocal.begin() as db:
            db.get(VehicleType, int(order["vehicle_type_id"])).enabled = True
    with SessionLocal.begin() as db:
        account = db.get(UserAccount, actors["ids"][1])
        previous = account.identity_status
        account.identity_status = "PENDING"
    try:
        response = command(actors, order, "accept")
        assert response.status_code == 403 and response.json()["error"]["code"] == "IDENTITY_REQUIRED"
    finally:
        with SessionLocal.begin() as db:
            db.get(UserAccount, actors["ids"][1]).identity_status = previous


def test_pickup_note_survives_replay_and_reaches_only_order_participants(actors):
    path = API + "/orders"
    body = {"quote_id": quote(actors)["quote_id"], "type": "IMMEDIATE", "pickup_note": " A口便利店 "}
    key = uuid4().hex
    headers = actors["PASSENGER"] | {"Idempotency-Key": key}
    created = client.post(path, headers=headers, json=body)
    assert created.status_code == 201
    order = created.json()["data"]
    assert order["pickup_note"] == "A口便利店"
    assert client.post(path, headers=headers, json=body).json()["data"] == order
    command(actors, order, "accept").raise_for_status()
    url = path + "/" + order["id"]
    assert client.get(url, headers=actors["DRIVER"]).json()["data"]["pickup_note"] == "A口便利店"
    assert client.get(url, headers=actors["OTHER"]).status_code == 404
