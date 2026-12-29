from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.auth import registration
from app.modules.auth.models import AuthSession, SmsChallenge, UserAccount
from app.modules.driver.models import DriverProfile
from app.modules.order.models import RequestDedup

client = TestClient(app)
api = "/api/v1/auth"


@pytest.fixture
def phone():
    number = "180" + str(uuid4().int)[:8]
    yield number
    with SessionLocal.begin() as db:
        ids = select(UserAccount.id).where(UserAccount.phone == number)
        for table in (AuthSession, DriverProfile):
            db.execute(delete(table).where(table.account_id.in_(ids)))
        db.execute(delete(UserAccount).where(UserAccount.phone == number))
        db.execute(delete(SmsChallenge).where(SmsChallenge.phone == number))
        db.execute(delete(RequestDedup).where(RequestDedup.account_scope == number))


def sms(phone):
    return client.post(
        api + "/sms", json={"phone": phone, "purpose": "REGISTER", "request_id": uuid4().hex}
    )


def form(phone, challenge):
    return {
        "phone": phone,
        "role": "PASSENGER",
        "password": "local-test-pw",
        "code": challenge["test_code"],
        "challenge_id": challenge["challenge_id"],
    }


@pytest.mark.parametrize("role", ["PASSENGER", "DRIVER"])
def test_registration_and_login(phone, role):
    challenge = sms(phone).json()["data"]
    body = form(phone, challenge) | {"role": role}
    assert client.post(api + "/register", json=body | {"role": "ADMIN"}).status_code == 422
    result = client.post(api + "/register", json=body)
    assert result.status_code == 201 and isinstance(result.json()["data"]["account_id"], str)
    assert client.post(api + "/register", json=body).status_code == 422
    session = client.post(api + "/login", json={"phone": phone, "password": body["password"]}).json()[
        "data"
    ]
    assert session["role"] == role
    duplicate = sms(phone)
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "PHONE_IN_USE"
    with SessionLocal() as db:
        assert db.scalars(select(SmsChallenge.id).filter_by(phone=phone)).all() == [
            int(challenge["challenge_id"])
        ]
    if role == "DRIVER":
        profile = client.get(
            "/api/v1/drivers/me", headers={"Authorization": "Bearer " + session["access_token"]}
        )
        assert profile.json()["data"]["qualification_status"] == "PENDING"


@pytest.mark.parametrize("valid", ["123456", "abcdef", ".,;:!?", "Ab1!_-", "a" * 128])
def test_registration_password_policy(phone, valid):
    body = form(phone, sms(phone).json()["data"])
    for invalid in (
        "abc12",
        "abc中文123",
        "abc１２３",
        "abc，123",
        "abc 123",
        "abc😀123",
        "abc@123",
        "abc123\n",
        "a" * 129,
    ):
        response = client.post(api + "/register", json=body | {"password": invalid})
        assert response.status_code == 422
        assert ["body", "password"] in response.json()["error"]["details"]
    assert client.post(api + "/register", json=body | {"password": valid}).status_code == 201


def test_sms_limits_and_binding(phone, monkeypatch):
    now = registration.utcnow()
    monkeypatch.setattr(registration, "utcnow", lambda: now)
    data = sms(phone).json()["data"]
    body = form(phone, data)
    assert data["expires_in"] == 300
    now += timedelta(seconds=59)
    limited = sms(phone)
    assert limited.status_code == 429 and limited.json()["error"]["details"]["retry_after_s"] == 1
    now += timedelta(seconds=1)
    assert sms(phone).status_code == 200
    wrong = "000000" if body["code"] != "000000" else "111111"
    assert client.post(api + "/register", json=body | {"code": wrong}).status_code == 422
    assert client.post(api + "/register", json=body | {"phone": "18000000000"}).status_code == 422
    with SessionLocal.begin() as db:
        row = db.get(SmsChallenge, int(data["challenge_id"]))
        row.purpose = "OTHER"
    assert client.post(api + "/register", json=body).status_code == 422
    with SessionLocal.begin() as db:
        db.get(SmsChallenge, int(data["challenge_id"])).purpose = "REGISTER"
    now += timedelta(seconds=240)
    assert client.post(api + "/register", json=body).status_code == 422


def test_competing_sends_and_registrations(phone):
    with ThreadPoolExecutor(2) as pool:
        sent = list(pool.map(sms, [phone, phone]))
        assert sorted(r.status_code for r in sent) == [200, 429]
        body = form(phone, next(r for r in sent if r.status_code == 200).json()["data"])
        results = list(pool.map(lambda _: client.post(api + "/register", json=body), range(2)))
    assert sorted(r.status_code for r in results) == [201, 422]


def test_duplicate_number_rolls_back_consumption(phone, monkeypatch):
    now = registration.utcnow()
    monkeypatch.setattr(registration, "utcnow", lambda: now)
    first = sms(phone).json()["data"]
    now += timedelta(seconds=60)
    data = sms(phone).json()["data"]
    assert client.post(api + "/register", json=form(phone, first)).status_code == 201
    response = client.post(api + "/register", json=form(phone, data) | {"role": "DRIVER"})
    assert response.status_code == 409 and response.json()["error"]["code"] == "PHONE_IN_USE"
    with SessionLocal() as db:
        assert db.get(SmsChallenge, int(data["challenge_id"])).consumed_at is None


def test_production_disables_test_sms(phone, monkeypatch):
    body = form(phone, sms(phone).json()["data"])
    monkeypatch.setattr(settings, "app_env", "production")
    assert sms(phone).status_code == 503
    assert client.post(api + "/register", json=body).status_code == 422
