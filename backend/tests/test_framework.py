import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app.db.session import SessionLocal, engine
from app.main import app
from app.modules.auth.models import UserAccount
from app.seed import DEMO_PASSWORD

client = TestClient(app)
api = "/api/v1"


def login(i):
    r = client.post(api + "/auth/login", json={"phone": f"1990000000{i}", "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["data"]["access_token"]}


def test_schema():
    inspect = sa.inspect(engine)
    names = set(inspect.get_table_names()) - {"alembic_version"}
    assert len(names) == 45
    assert sum(len(inspect.get_columns(n)) for n in names) == 389
    assert "destination_change_json" in {c["name"] for c in inspect.get_columns("ride_order")}
    assert len(inspect.get_foreign_keys("driver_profile")) == 4
    with SessionLocal() as db:
        assert db.scalar(sa.select(sa.func.count(UserAccount.id))) == 3


def test_health():
    r = client.get(api + "/health")
    assert r.json()["data"]["status"] == "ok"
    assert r.headers["X-Trace-Id"] == r.json()["trace_id"]
    assert client.get("/openapi.json").status_code == 200


@pytest.mark.parametrize(
    ("i", "route", "role"),
    [(1, "/me/contacts", "PASSENGER"), (2, "/drivers/me", "DRIVER"), (3, "/admin/overview", "ADMIN")],
)
def test_role(i, route, role):
    h = login(i)
    assert client.get(api + route, headers=h).status_code == 200
    me = client.get(api + "/me", headers=h).json()["data"]
    assert me["role"] == role and "****" in me["phone"]
    assert (
        client.get(api + ("/me/contacts" if i != 1 else "/admin/overview"), headers=h).status_code == 403
    )
    assert client.post(api + "/auth/logout", headers=h).status_code == 200
    assert client.get(api + "/me", headers=h).status_code == 401


def test_demo_and_order_pagination():
    h = login(1)
    r = client.get(api + "/demo/route", headers=h, params={"origin": "北门", "destination": "体育馆"})
    assert r.json()["data"] == {
        "distance_m": 1300.0,
        "duration_s": 182.0,
        "estimated_fare": "8.00",
        "simulated": True,
        "source": "SELF_DIJKSTRA",
        "method": "HISTORICAL",
        "network_version": "campus-demo-v1",
    }
    assert client.get(api + "/orders", headers=h).json()["data"]["total"] == 0
    assert client.get(api + "/orders?page_size=101", headers=h).status_code == 422
    assert client.get(api + "/orders", headers=login(3)).status_code == 403


def test_errors():
    assert client.get(api + "/me").status_code == 401
    for phone, expected, message in [
        ("19900000001", 401, "手机号或密码错误"),
        ("19900000008", 401, "该手机号未注册"),
        ("xxx", 422, None),
    ]:
        r = client.post(api + "/auth/login", json={"phone": phone, "password": "bad_password"})
        assert r.status_code == expected and "bad_password" not in r.text
        if message:
            assert r.json()["error"]["code"] == "INVALID_CREDENTIALS"
            assert r.json()["error"]["message"] == message
        assert r.json()["error"]["trace_id"] == r.headers["x-trace-id"]


def test_revocation():
    h = login(2)
    with SessionLocal.begin() as db:
        driver = db.scalar(sa.select(UserAccount).filter_by(role="DRIVER"))
        driver.session_version += 1
    assert client.get(api + "/me", headers=h).status_code == 401
