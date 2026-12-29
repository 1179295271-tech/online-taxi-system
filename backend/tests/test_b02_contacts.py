from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.main import app
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.auth.service import hasher
from app.modules.passenger.models import EmergencyContact
from app.seed import DEMO_PASSWORD

client = TestClient(app)
path = "/api/v1/me/contacts"
body = {"name": "测试联系人", "phone": "13800000001"}


def login(phone):
    r = client.post("/api/v1/auth/login", json={"phone": phone, "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["data"]["access_token"]}


@pytest.fixture
def passengers():
    phones = ["19900000111", "19900000112"]
    with SessionLocal.begin() as db:
        for phone in phones:
            db.add(
                UserAccount(
                    phone=phone,
                    password_hash=hasher.hash(DEMO_PASSWORD),
                    role="PASSENGER",
                    display_name="B02 test",
                    status="ACTIVE",
                )
            )
    try:
        yield [login(phone) for phone in phones]
    finally:
        with SessionLocal.begin() as db:
            ids = select(UserAccount.id).where(UserAccount.phone.in_(phones))
            for model in (EmergencyContact, AuthSession):
                db.execute(delete(model).where(model.account_id.in_(ids)))
            db.execute(delete(UserAccount).where(UserAccount.phone.in_(phones)))


def data(response, status=200):
    assert response.status_code == status, response.text
    assert response.json()["trace_id"] == response.headers["X-Trace-Id"]
    return response.json()["data"]


def assert_error(response, status, code):
    assert response.status_code == status, response.text
    error = response.json()["error"]
    assert error["code"] == code
    assert error["trace_id"] == response.headers["X-Trace-Id"]
    return error


def test_crud_and_repeat_create(passengers):
    first, second = passengers
    assert data(client.get(path, headers=first)) == []
    new = data(client.post(path, headers=first, json=body), 201)
    assert new == {"id": new["id"], **body} and isinstance(new["id"], str)
    assert (
        data(
            client.post(path, headers=first, json={"name": " 测试联系人 ", "phone": " 13800000001 "}),
            201,
        )
        == new
    )
    assert data(client.get(path, headers=first)) == [new]
    assert data(client.get(path, headers=second)) == []
    url = f"{path}/{new['id']}"
    edited = data(client.patch(url, headers=first, json={"name": "编辑后", "phone": "13900000002"}))
    assert edited == {"id": new["id"], "name": "编辑后", "phone": "13900000002"}
    assert (
        data(client.patch(url, headers=first, json={"name": "编辑后", "phone": "13900000002"})) == edited
    )
    assert data(client.get(path, headers=first)) == [edited]
    assert data(client.delete(url, headers=first)) is True
    assert data(client.get(path, headers=first)) == []
    assert_error(client.delete(url, headers=first), 404, "RESOURCE_NOT_FOUND")


def test_ownership_and_duplicate_scope(passengers):
    first, second = passengers
    a = data(client.post(path, headers=first, json=body), 201)
    b = data(client.post(path, headers=second, json=body), 201)
    assert a["id"] != b["id"]
    url = f"{path}/{a['id']}"
    assert_error(client.patch(url, headers=second, json=body), 404, "RESOURCE_NOT_FOUND")
    assert_error(client.delete(url, headers=second), 404, "RESOURCE_NOT_FOUND")
    assert data(client.get(path, headers=first)) == [a]
    assert data(client.get(path, headers=second)) == [b]


@pytest.mark.parametrize("phone", [None, "19900000002", "19900000003"])
@pytest.mark.parametrize("method,suffix", [("GET", ""), ("POST", ""), ("PATCH", "/1"), ("DELETE", "/1")])
def test_require_passenger(phone, method, suffix):
    headers = login(phone) if phone else {}
    r = client.request(
        method, path + suffix, headers=headers, json=body if method in ("POST", "PATCH") else None
    )
    assert_error(r, 403 if phone else 401, "FORBIDDEN" if phone else "SESSION_EXPIRED")


@pytest.mark.parametrize(
    "invalid",
    [
        {"name": " ", "phone": body["phone"]},
        {"name": "人" * 65, "phone": body["phone"]},
        {"name": "a", "phone": "23800000001"},
        {"name": "a", "phone": "1380000000"},
        {"name": "a", "phone": "1380000000x"},
        {"name": "a", "phone": "１３８０００００００１"},
        {"name": "a"},
        {**body, "account_id": 2},
    ],
)
def test_invalid_fields(passengers, invalid):
    h, _ = passengers
    assert_error(client.post(path, headers=h, json=invalid), 422, "INVALID_ARGUMENT")
    original = data(client.post(path, headers=h, json=body), 201)
    assert_error(
        client.patch(f"{path}/{original['id']}", headers=h, json=invalid), 422, "INVALID_ARGUMENT"
    )
    assert data(client.get(path, headers=h)) == [original]


def test_duplicate_edit_and_bad_id(passengers):
    first, _ = passengers
    a = data(client.post(path, headers=first, json=body), 201)
    b = data(client.post(path, headers=first, json={**body, "name": "另一个人"}), 201)
    assert_error(client.patch(f"{path}/{b['id']}", headers=first, json=body), 409, "STATE_CONFLICT")
    for invalid in ("abc", "0", "-1", "1" * 21):
        assert_error(client.delete(f"{path}/{invalid}", headers=first), 422, "INVALID_ARGUMENT")
    assert data(client.get(path, headers=first)) == [a, b]


def test_concurrent_create(passengers):
    first, _ = passengers
    barrier = Barrier(2)

    def send():
        barrier.wait(timeout=10)
        with TestClient(app) as local:
            return data(local.post(path, headers=first, json=body), 201)

    with ThreadPoolExecutor(max_workers=2) as pool:
        x, y = pool.submit(send), pool.submit(send)
        a, b = x.result(timeout=15), y.result(timeout=15)
    assert a == b
    assert data(client.get(path, headers=first)) == [a]
