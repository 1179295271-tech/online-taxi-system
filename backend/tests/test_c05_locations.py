"""C05 位置接收：校验、去重，IN_TRIP 才把载客观测转交 D（D04 服务用测试替身）。"""

import itertools
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, update

from app.db.session import SessionLocal
from app.main import app
from app.modules.admin.models import VehicleType
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.auth.service import digest
from app.modules.driver import service
from app.modules.driver.models import DriverLocation, DriverProfile, DriverShift, Vehicle
from app.modules.driver.simulator import simulated_samples
from app.modules.intelligent.models import RouteQuote
from app.modules.order.models import (
    DispatchOffer,
    OrderStatusLog,
    OutboxEvent,
    RequestDedup,
    RideOrder,
    TripSample,
)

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
        )
        ids = {
            "profile_id": profile.id,
            "vehicle_id": vehicle.id,
            "vehicle_type_id": vehicle.vehicle_type_id,
        }
        db.execute(
            update(DriverProfile)
            .where(DriverProfile.id == profile.id)
            .values(online=False, active_vehicle_id=None, busy_order_id=None, pending_offer_id=None)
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
            )
        )
        db.execute(delete(DriverShift).where(DriverShift.driver_id == ids["profile_id"]))
        db.execute(delete(DriverLocation).where(DriverLocation.driver_id == ids["profile_id"]))
        db.execute(delete(TripSample))
        db.execute(delete(OutboxEvent))
        db.execute(delete(OrderStatusLog))
        db.execute(delete(DispatchOffer))
        db.execute(delete(RideOrder))
        db.execute(delete(RouteQuote))
        db.execute(delete(RequestDedup).where(RequestDedup.action.like("order.%")))
        tokens = [result[role]["Authorization"].split()[1] for role in ("DRIVER", "PASSENGER")]
        db.execute(delete(AuthSession).where(AuthSession.token_digest.in_([digest(t) for t in tokens])))


def go_online(env):
    r = client.post(
        API + "/drivers/me/online",
        headers=env["DRIVER"],
        json={"online": True, "vehicle_id": str(env["ids"]["vehicle_id"])},
    )
    assert r.status_code == 200, r.text


def upload(env, body, role="DRIVER"):
    return client.post(API + "/drivers/me/locations", headers=env[role], json=body)


def sample(collected_at, lon=117.1, lat=39.1, **over):
    body = {
        "longitude": lon,
        "latitude": lat,
        "coord_system": "GCJ02",
        "collected_at": collected_at.isoformat(),
        "source": "SIMULATED",
    }
    body.update(over)
    return body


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


class StubObservation:
    """按 D04 交接的 TripObservationPort 语义模拟 record（去重、quality）。"""

    def __init__(self):
        self.calls = []
        self.quality = "VALID"

    def record(self, db, order_id, driver_id, seq_no, position, *, trusted_cumulative_m=None):
        self.calls.append((order_id, driver_id, seq_no))
        existing = db.scalar(select(TripSample).filter_by(order_id=int(order_id), seq_no=seq_no))
        if existing is not None:
            return SimpleNamespace(
                seq_no=seq_no,
                quality=existing.quality,
                cumulative_m=existing.cumulative_m,
                replayed=True,
            )
        db.add(
            TripSample(
                order_id=int(order_id),
                seq_no=seq_no,
                longitude=position.longitude,
                latitude=position.latitude,
                sampled_at=position.collected_at.astimezone(UTC).replace(tzinfo=None),
                cumulative_m=Decimal("0.000"),
                source=str(position.source),
                quality=self.quality,
            )
        )
        db.flush()
        return SimpleNamespace(
            seq_no=seq_no, quality=self.quality, cumulative_m=Decimal("0.000"), replayed=False
        )


def test_location_requires_online_and_validates_sample(env):
    now = datetime.now(UTC)
    # 未出车不能上传
    r = upload(env, sample(now))
    assert r.status_code == 409 and r.json()["error"]["code"] == "DRIVER_OFFLINE"
    go_online(env)
    r = upload(env, sample(now))
    assert r.status_code == 200, r.text
    data = r.json()["data"]
    assert data["status"] == "ACCEPTED" and data["received_at"]
    with SessionLocal() as db:
        row = db.get(DriverLocation, env["ids"]["profile_id"])
        assert row is not None and float(row.longitude) == 117.1
        assert row.coord_system == "GCJ02" and row.source == "SIMULATED"
        latest = service.driver_locations.latest(db, str(env["ids"]["profile_id"]))
        assert latest is not None and latest.longitude == 117.1
    # 同一采样重传：返回原接收时间，不覆盖、不报错
    again = upload(env, sample(now))
    assert again.status_code == 200
    assert again.json()["data"]["received_at"] == data["received_at"]
    # 同一采样时间不同位置 → 冲突
    conflict = upload(env, sample(now, lon=117.2))
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "OBSERVATION_CONFLICT"
    # 旧采样时间被拒
    old = upload(env, sample(now - timedelta(seconds=30)))
    assert old.status_code == 422 and old.json()["error"]["code"] == "INVALID_OBSERVATION_TIME"
    # 未来时间被拒
    future = upload(env, sample(now + timedelta(seconds=30)))
    assert future.status_code == 422
    # 坐标系必须是 GCJ02
    wgs = upload(env, sample(now, coord_system="WGS84"))
    assert wgs.status_code == 422 and wgs.json()["error"]["code"] == "INVALID_COORDINATE"
    # 客户端不能带总里程等额外字段
    extra = upload(env, sample(now, cumulative_m=123.4))
    assert extra.status_code == 422
    # 坐标范围
    assert upload(env, sample(now, lat=123)).status_code == 422
    # 乘客不能上传
    assert upload(env, sample(now), role="PASSENGER").status_code == 403


def test_location_observes_only_in_trip(env, monkeypatch):
    stub = StubObservation()
    monkeypatch.setattr(service, "_trip_observations", lambda: stub)
    go_online(env)
    order = create_order(env)
    accepted = client.post(
        API + f"/orders/{order['id']}/accept",
        headers=env["DRIVER"] | {"Idempotency-Key": uuid4().hex},
        json={"expected_version": order["version"]},
    )
    assert accepted.status_code == 200, accepted.text
    base = datetime.now(UTC) - timedelta(seconds=6)
    # ACCEPTED（IN_TRIP 之外）：只更新最新位置，不转交载客观测
    r = upload(env, sample(base))
    assert r.status_code == 200 and r.json()["data"]["status"] == "ACCEPTED"
    assert stub.calls == []
    with SessionLocal() as db:
        assert db.scalar(select(func.count(TripSample.id))) == 0
        db.execute(
            update(RideOrder)
            .where(RideOrder.id == int(order["id"]))
            .values(status="IN_TRIP", started_at=datetime.now(UTC).replace(tzinfo=None))
        )
        db.commit()
    # IN_TRIP：第一条 seq=0，第二条 seq=1
    r1 = upload(env, sample(base + timedelta(seconds=1)))
    assert r1.status_code == 200 and r1.json()["data"]["status"] == "ACCEPTED"
    assert stub.calls[-1] == (order["id"], str(env["ids"]["profile_id"]), 0)
    r2 = upload(env, sample(base + timedelta(seconds=2), lon=117.1005))
    assert r2.status_code == 200
    assert stub.calls[-1] == (order["id"], str(env["ids"]["profile_id"]), 1)
    # 网络重传同一样本复用原序号，不重复累计
    r3 = upload(env, sample(base + timedelta(seconds=2), lon=117.1005))
    assert r3.status_code == 200 and r3.json()["data"]["status"] == "ACCEPTED"
    assert stub.calls[-1] == (order["id"], str(env["ids"]["profile_id"]), 1)
    with SessionLocal() as db:
        assert db.scalar(select(func.count(TripSample.id))) == 2
    # 观测质量 SUSPECT 原样返回
    stub.quality = "SUSPECT"
    r4 = upload(env, sample(base + timedelta(seconds=3), lon=117.101))
    assert r4.status_code == 200 and r4.json()["data"]["status"] == "SUSPECT"


def test_simulator_generates_periodic_samples():
    start = datetime(2027, 1, 2, 8, 0, tzinfo=UTC)
    samples = simulated_samples([(117.1, 39.1), (117.2, 39.1)], 5, start_at=start)
    assert [s["longitude"] for s in samples] == [117.1, 117.125, 117.15, 117.175, 117.2]
    assert [s["latitude"] for s in samples] == [39.1] * 5
    assert all(s["source"] == "SIMULATED" and s["coord_system"] == "GCJ02" for s in samples)
    times = [datetime.fromisoformat(s["collected_at"]) for s in samples]
    assert all(b - a == timedelta(seconds=5) for a, b in itertools.pairwise(times))
