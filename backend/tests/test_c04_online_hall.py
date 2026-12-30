"""C04 出收车与接单大厅：HTTP 集成、资格/位置/车型过滤。"""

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
from app.modules.driver.models import DriverLocation, DriverProfile, DriverShift, Vehicle
from app.modules.intelligent.models import RouteQuote
from app.modules.order.models import DispatchOffer, OrderStatusLog, OutboxEvent, RequestDedup, RideOrder

API = "/api/v1"
client = TestClient(app)


def headers(role):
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
def env():
    with SessionLocal() as db:
        driver_account = db.scalar(select(UserAccount).filter_by(role="DRIVER"))
        profile = db.scalar(select(DriverProfile).filter_by(account_id=driver_account.id))
        vehicle = db.scalar(select(Vehicle).filter_by(driver_id=profile.id))
        before = (
            profile.online,
            profile.active_vehicle_id,
            profile.busy_order_id,
            profile.pending_offer_id,
            profile.version,
            profile.qualification_status,
        )
        vehicle_before = (vehicle.enabled, vehicle.approval_status)
        ids = {
            "profile_id": profile.id,
            "vehicle_id": vehicle.id,
            "vehicle_type_id": vehicle.vehicle_type_id,
            "driver_account_id": driver_account.id,
        }
        db.execute(
            update(DriverProfile)
            .where(DriverProfile.id == profile.id)
            .values(
                online=False,
                active_vehicle_id=None,
                busy_order_id=None,
                pending_offer_id=None,
            )
        )
        db.execute(delete(DriverLocation).where(DriverLocation.driver_id == profile.id))
        db.commit()
    result = {"DRIVER": headers("DRIVER"), "PASSENGER": headers("PASSENGER"), "ids": ids}
    yield result
    with SessionLocal.begin() as db:
        db.execute(
            update(DriverProfile)
            .where(DriverProfile.id == ids["profile_id"])
            .values(
                online=before[0],
                active_vehicle_id=before[1],
                busy_order_id=before[2],
                pending_offer_id=before[3],
                version=before[4],
                qualification_status=before[5],
            )
        )
        db.execute(
            update(Vehicle)
            .where(Vehicle.id == ids["vehicle_id"])
            .values(enabled=vehicle_before[0], approval_status=vehicle_before[1])
        )
        db.execute(delete(DriverShift).where(DriverShift.driver_id == ids["profile_id"]))
        db.execute(delete(DriverLocation).where(DriverLocation.driver_id == ids["profile_id"]))
        db.execute(delete(OutboxEvent))
        db.execute(delete(OrderStatusLog))
        db.execute(delete(DispatchOffer))
        db.execute(delete(RideOrder))
        db.execute(delete(RouteQuote))
        db.execute(delete(RequestDedup).where(RequestDedup.action.like("order.%")))
        db.execute(delete(VehicleType).where(VehicleType.code == "OTHER"))
        tokens = [result[role]["Authorization"].split()[1] for role in ("DRIVER", "PASSENGER")]
        db.execute(delete(AuthSession).where(AuthSession.token_digest.in_([digest(t) for t in tokens])))


def create_order(env):
    with SessionLocal() as db:
        kind = db.scalar(select(VehicleType).filter_by(code="DEMO"))
    quoted = client.post(
        API + "/quotes",
        headers=env["PASSENGER"],
        json={
            "origin": {"name": "北门", "longitude": 117.1, "latitude": 39.1, "coord_system": "GCJ02"},
            "destination": {
                "name": "体育馆",
                "longitude": 117.108,
                "latitude": 39.1,
                "coord_system": "GCJ02",
            },
            "vehicle_type_id": str(kind.id),
            "departure_at": datetime.now(UTC).isoformat(),
        },
    )
    assert quoted.status_code == 201, quoted.text
    created = client.post(
        API + "/orders",
        headers=env["PASSENGER"] | {"Idempotency-Key": uuid4().hex},
        json={"quote_id": quoted.json()["data"]["quote_id"], "type": "IMMEDIATE"},
    )
    assert created.status_code == 201, created.text
    return created.json()["data"]


def test_online_offline_lifecycle(env):
    h = env["DRIVER"]
    vid = str(env["ids"]["vehicle_id"])
    pid = env["ids"]["profile_id"]
    r = client.post(API + "/drivers/me/online", headers=h, json={"online": True, "vehicle_id": vid})
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["online"] is True and data["active_vehicle_id"] == vid
    assert data["online_at"] is not None and data["eligible_until"] is None
    with SessionLocal() as db:
        profile = db.get(DriverProfile, pid)
        assert profile.online and profile.active_vehicle_id == env["ids"]["vehicle_id"]
        open_shifts = db.scalars(
            select(DriverShift).where(DriverShift.driver_id == pid, DriverShift.offline_at.is_(None))
        ).all()
        assert len(open_shifts) == 1
    # 同状态重放：返回当前状态，不新增班次
    again = client.post(API + "/drivers/me/online", headers=h, json={"online": True, "vehicle_id": vid})
    assert again.status_code == 200 and again.json()["data"]["online"] is True
    with SessionLocal() as db:
        assert db.scalar(select(func.count(DriverShift.id)).where(DriverShift.driver_id == pid)) == 1
    # 收车：关闭班次
    off = client.post(API + "/drivers/me/online", headers=h, json={"online": False})
    assert off.status_code == 200
    assert off.json()["data"] == {
        "driver_id": str(pid),
        "online": False,
        "active_vehicle_id": None,
        "online_at": None,
        "eligible_until": None,
    }
    with SessionLocal() as db:
        profile = db.get(DriverProfile, pid)
        assert profile.online is False and profile.active_vehicle_id is None
        assert (
            db.scalar(
                select(func.count(DriverShift.id)).where(
                    DriverShift.driver_id == pid, DriverShift.offline_at.is_(None)
                )
            )
            == 0
        )
    # 重复收车幂等
    assert client.post(API + "/drivers/me/online", headers=h, json={"online": False}).status_code == 200


def test_online_requires_approved_qualification_and_vehicle(env):
    h = env["DRIVER"]
    vid = str(env["ids"]["vehicle_id"])
    pid = env["ids"]["profile_id"]
    vid_pk = env["ids"]["vehicle_id"]
    with SessionLocal.begin() as db:
        db.execute(
            update(DriverProfile).where(DriverProfile.id == pid).values(qualification_status="PENDING")
        )
    r = client.post(API + "/drivers/me/online", headers=h, json={"online": True, "vehicle_id": vid})
    assert r.status_code == 409 and r.json()["error"]["code"] == "DRIVER_INELIGIBLE"
    assert "QUALIFICATION_INVALID" in r.json()["error"]["details"]["reason_codes"]
    with SessionLocal.begin() as db:
        db.execute(
            update(DriverProfile).where(DriverProfile.id == pid).values(qualification_status="APPROVED")
        )
    with SessionLocal.begin() as db:
        db.execute(update(Vehicle).where(Vehicle.id == vid_pk).values(enabled=False))
    r = client.post(API + "/drivers/me/online", headers=h, json={"online": True, "vehicle_id": vid})
    assert r.status_code == 409 and r.json()["error"]["code"] == "DRIVER_INELIGIBLE"
    assert "VEHICLE_UNAVAILABLE" in r.json()["error"]["details"]["reason_codes"]
    with SessionLocal.begin() as db:
        db.execute(
            update(Vehicle).where(Vehicle.id == vid_pk).values(enabled=True, approval_status="PENDING")
        )
    r = client.post(API + "/drivers/me/online", headers=h, json={"online": True, "vehicle_id": vid})
    assert r.status_code == 409 and "VEHICLE_UNAVAILABLE" in r.json()["error"]["details"]["reason_codes"]
    with SessionLocal.begin() as db:
        db.execute(update(Vehicle).where(Vehicle.id == vid_pk).values(approval_status="APPROVED"))
    # 不存在的车辆 / 别人的车辆不暴露
    assert (
        client.post(
            API + "/drivers/me/online", headers=h, json={"online": True, "vehicle_id": "999999"}
        ).status_code
        == 404
    )
    # 只有司机角色可调用
    assert (
        client.post(
            API + "/drivers/me/online",
            headers=env["PASSENGER"],
            json={"online": True, "vehicle_id": vid},
        ).status_code
        == 403
    )
    # 契约：出车必须带 vehicle_id，收车不能带
    assert client.post(API + "/drivers/me/online", headers=h, json={"online": True}).status_code == 422
    assert (
        client.post(
            API + "/drivers/me/online", headers=h, json={"online": False, "vehicle_id": vid}
        ).status_code
        == 422
    )


def test_hall_requires_online_fresh_location_and_filters_orders(env):
    h = env["DRIVER"]
    vid = str(env["ids"]["vehicle_id"])
    pid = env["ids"]["profile_id"]
    # 未出车
    r = client.get(API + "/drivers/me/hall", headers=h)
    assert r.status_code == 409 and "DRIVER_OFFLINE" in r.json()["error"]["details"]["reason_codes"]
    assert (
        client.post(
            API + "/drivers/me/online", headers=h, json={"online": True, "vehicle_id": vid}
        ).status_code
        == 200
    )
    # 没有位置 → LOCATION_STALE
    r = client.get(API + "/drivers/me/hall", headers=h)
    assert r.status_code == 409 and r.json()["error"]["code"] == "LOCATION_STALE"
    stale = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=30)
    with SessionLocal.begin() as db:
        db.add(
            DriverLocation(
                driver_id=pid,
                longitude=117.1,
                latitude=39.1,
                coord_system="GCJ02",
                collected_at=stale,
                received_at=stale,
                source="SIMULATED",
            )
        )
    assert client.get(API + "/drivers/me/hall", headers=h).status_code == 409
    fresh = datetime.now(UTC).replace(tzinfo=None)
    with SessionLocal.begin() as db:
        db.execute(
            update(DriverLocation)
            .where(DriverLocation.driver_id == pid)
            .values(collected_at=fresh, received_at=fresh)
        )
    r = client.get(API + "/drivers/me/hall", headers=h)
    assert r.status_code == 200 and r.json()["data"]["total"] == 0
    # 生成一张当前可抢的即时单
    order = create_order(env)
    r = client.get(API + "/drivers/me/hall", headers=h)
    assert r.status_code == 200
    body = r.json()["data"]
    assert body["total"] == 1 and body["page"] == 1 and body["page_size"] == 20
    item = body["items"][0]
    assert item["id"] == order["id"] and item["order_no"] == order["order_no"]
    assert item["status"] == "DISPATCHING" and item["version"] == order["version"]
    assert item["vehicle_type_id"] == str(env["ids"]["vehicle_type_id"])
    assert item["origin"]["name"] == "北门" and item["destination"]["name"] == "体育馆"
    assert item["appointment_at"] is None and item["accept_deadline"] is not None
    assert item["estimated_fare"] is not None
    # 分页参数校验
    assert client.get(API + "/drivers/me/hall?page=0", headers=h).status_code == 422
    assert client.get(API + "/drivers/me/hall?page_size=101", headers=h).status_code == 422
    # 乘客角色不可用
    assert client.get(API + "/drivers/me/hall", headers=env["PASSENGER"]).status_code == 403
    # 其它车型的单不出现
    with SessionLocal.begin() as db:
        other = VehicleType(code="OTHER", name="其他车型")
        db.add(other)
        db.flush()
        db.execute(
            update(RideOrder).where(RideOrder.id == int(order["id"])).values(vehicle_type_id=other.id)
        )
        other_id = other.id
    assert client.get(API + "/drivers/me/hall", headers=h).json()["data"]["total"] == 0
    with SessionLocal.begin() as db:
        db.execute(
            update(RideOrder)
            .where(RideOrder.id == int(order["id"]))
            .values(vehicle_type_id=env["ids"]["vehicle_type_id"])
        )
        db.execute(delete(VehicleType).where(VehicleType.id == other_id))
    # 超过接单期限的单不出现
    past = datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=1)
    with SessionLocal.begin() as db:
        db.execute(
            update(RideOrder).where(RideOrder.id == int(order["id"])).values(accept_deadline=past)
        )
    assert client.get(API + "/drivers/me/hall", headers=h).json()["data"]["total"] == 0
    with SessionLocal.begin() as db:
        db.execute(
            update(RideOrder)
            .where(RideOrder.id == int(order["id"]))
            .values(accept_deadline=past + timedelta(minutes=10))
        )
    # 司机占用时不能看大厅，也不能收车
    with SessionLocal.begin() as db:
        db.execute(
            update(DriverProfile).where(DriverProfile.id == pid).values(busy_order_id=int(order["id"]))
        )
    r = client.get(API + "/drivers/me/hall", headers=h)
    assert r.status_code == 409 and "DRIVER_BUSY" in r.json()["error"]["details"]["reason_codes"]
    r = client.post(API + "/drivers/me/online", headers=h, json={"online": False})
    assert r.status_code == 409 and r.json()["error"]["code"] == "DRIVER_BUSY"
    with SessionLocal.begin() as db:
        db.execute(update(DriverProfile).where(DriverProfile.id == pid).values(busy_order_id=None))
