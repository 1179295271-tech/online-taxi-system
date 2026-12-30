import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from unittest.mock import Mock
from urllib.parse import parse_qs
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pydantic import SecretStr
from sqlalchemy import delete, select, update

from app.core.config import settings
from app.core.http import BusinessError
from app.db.session import SessionLocal
from app.integrations.sms import adapter
from app.main import app
from app.modules.admin.models import AuditEvent
from app.modules.auth import files, login_limit, service
from app.modules.auth.contracts import SmsRequest
from app.modules.auth.models import AuthSession, LoginWindow, PrivateFile, SmsChallenge, UserAccount
from app.seed import DEMO_PASSWORD

client = TestClient(app, base_url="http://testserver/api/v1/")


def number():
    return "183" + str(uuid4().int)[:8]


def credentials(phone, password):
    return {"phone": phone, "password": password}


def headers(phone, password):
    r = client.post("auth/login", json=credentials(phone, password))
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["data"]["access_token"]}


def test_phone_quota_is_shared_between_requests_and_expires(monkeypatch):
    monkeypatch.setattr(settings, "login_phone_limit", 2)
    phone = number()

    def attempt(i):
        return client.post(
            "auth/login", json=credentials(phone, "invalid"), headers={"X-Forwarded-For": f"192.0.2.{i}"}
        )

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(attempt, range(6)))
    assert sorted(r.status_code for r in results) == [401, 401, 429, 429, 429, 429]
    for r in results:
        if r.status_code == 429:
            err = r.json()["error"]
            assert err["code"] == "LOGIN_RATE_LIMITED"
            assert (
                1
                <= int(r.headers["Retry-After"])
                == err["details"]["retry_after_s"]
                <= settings.login_cooldown_seconds
            )
    with SessionLocal.begin() as db:
        db.execute(
            update(LoginWindow)
            .filter_by(scope=login_limit.scope("phone", phone))
            .values(blocked_until=service.utcnow())
        )
    assert attempt(7).status_code == 401


def test_source_quota_applies_across_numbers_and_success_releases_only_phone_slot(monkeypatch):
    peer = uuid4().hex
    custom = TestClient(app, base_url="http://local/api/v1/", client=(peer, 12345))
    monkeypatch.setattr(settings, "login_source_limit", 2)
    body = credentials("19900000003", DEMO_PASSWORD)
    assert custom.post("auth/login", json=body).status_code == 200
    assert custom.post("auth/login", json=credentials(number(), "bad")).status_code == 401
    assert (
        custom.post(
            "auth/login", json=credentials(number(), "bad"), headers={"X-Forwarded-For": "192.0.2.77"}
        ).status_code
        == 429
    )


@pytest.fixture
def account(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "private_file_root", tmp_path)
    phone = number()
    with SessionLocal.begin() as db:
        row = UserAccount(
            phone=phone,
            role="PASSENGER",
            display_name="A04",
            password_hash=service.hasher.hash("private-pass"),
        )
        db.add(row)
        db.flush()
        pk = row.id
    yield phone, pk
    with SessionLocal.begin() as db:
        db.execute(delete(AuditEvent).filter_by(object_type="USER_ACCOUNT", object_id=str(pk)))
        db.execute(delete(PrivateFile).filter_by(owner_id=pk))
        db.execute(delete(AuthSession).filter_by(account_id=pk))
        db.execute(delete(UserAccount).filter_by(id=pk))


def test_success_resets_streak(account, monkeypatch):
    phone, _ = account
    monkeypatch.setattr(settings, "login_phone_limit", 2)
    for password, status in [("bad", 401), ("private-pass", 200), ("bad", 401), ("private-pass", 200)]:
        assert client.post("auth/login", json=credentials(phone, password)).status_code == status


def test_rolling_two_minutes_sixth_starts_one_minute_cooldown(account, monkeypatch):
    phone, _ = account
    started = service.utcnow()

    def attempt(seconds, expected, *, valid=False, wait=None):
        monkeypatch.setattr(login_limit, "now_utc", lambda: started + timedelta(seconds=seconds))
        password = "private-pass" if valid else "bad"
        r = client.post("auth/login", json=credentials(phone, password))
        assert r.status_code == expected
        if wait is not None:
            assert r.json()["error"]["details"] == {"scope": "phone", "retry_after_s": wait}
            assert int(r.headers["Retry-After"]) == wait

    # At t=120 the first error falls outside the rolling window; later failures still count.
    for t in [0, 35, 50, 70, 90, 120]:
        attempt(t, 401)
    attempt(130, 429, valid=True, wait=60)
    attempt(150, 429, wait=40)
    attempt(189.5, 429, valid=True, wait=1)
    attempt(190, 200, valid=True)
    attempt(191, 401)


def test_disable_reenable_file_permissions_and_audit(account, caplog):
    phone, pk = account
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    owner = headers(phone, "private-pass")
    second = headers(phone, "private-pass")
    admin = headers("19900000003", DEMO_PASSWORD)
    pic = BytesIO()
    Image.new("RGB", (2, 2)).save(pic, "PNG")
    upload = client.post(
        "files",
        headers=owner,
        data={"purpose": "AVATAR"},
        files={"file": ("private-name.png", pic.getvalue(), "image/png")},
    )
    fid = upload.json()["data"]["file_id"]
    assert client.get("files/" + fid, headers=owner).content == pic.getvalue()
    assert client.get("files/" + fid, headers=admin).status_code == 404
    path = f"admin/accounts/{pk}"
    payload = {"status": "DISABLED", "reason": "A04 验收"}
    assert client.patch(path, headers=owner, json=payload).status_code == 403
    with SessionLocal() as db:
        principal = service.resolve(db, owner["Authorization"].split()[1])
        db.commit()
        assert client.patch(path, headers=admin, json=payload).status_code == 200
        with pytest.raises(BusinessError, match="停用"):
            files.open_authorized(db, principal, fid, "AVATAR")
    assert client.post("auth/login", json=credentials(phone, "private-pass")).status_code == 401
    assert client.patch(path, headers=admin, json=payload | {"status": "ACTIVE"}).status_code == 200
    for h in (owner, second):
        for route in ("me", "files/" + fid):
            r = client.get(route, headers=h)
            assert r.status_code == 401 and r.json()["error"]["code"] == "SESSION_REVOKED"
        assert client.patch("me", headers=h, json={"display_name": "旧会话"}).status_code == 401
    new = headers(phone, "private-pass")
    assert client.get("files/" + fid, headers=new).status_code == 200
    with SessionLocal.begin() as db:
        db.execute(
            update(AuthSession)
            .filter_by(token_digest=service.digest(new["Authorization"].split()[1]))
            .values(expires_at=service.utcnow() - timedelta(seconds=1))
        )
    assert client.get("files/" + fid, headers=new).status_code == 401
    for text in (phone, "private-pass", "private-name.png", owner["Authorization"].split()[1]):
        assert text not in caplog.text


@pytest.fixture
def provider(monkeypatch):
    monkeypatch.setattr(settings, "sms_provider", "yunpian")
    monkeypatch.setattr(settings, "yunpian_api_key", SecretStr("private-provider-key"))
    monkeypatch.setattr(settings, "sms_register_template", "【测试】注册验证码{code}")
    monkeypatch.setattr(settings, "sms_change_phone_template", "【测试】换号验证码{code}")
    transport = Mock()
    monkeypatch.setattr(adapter, "HTTPSConnection", transport)
    response = transport.return_value.getresponse.return_value
    response.status = 200
    response.read.return_value = b'{"code":0,"sid":12345678901}'
    return transport


@pytest.mark.parametrize("purpose", ["REGISTER", "CHANGE_PHONE"])
def test_real_adapter_through_http(provider, monkeypatch, purpose, caplog):
    monkeypatch.setattr(settings, "app_env", "production")
    caplog.set_level(logging.INFO, logger="uvicorn.error")
    phone = number()
    url, h = (
        ("auth/sms", {})
        if purpose == "REGISTER"
        else ("me/phone/sms", headers("19900000001", DEMO_PASSWORD))
    )
    r = client.post(url, headers=h, json={"phone": phone, "purpose": purpose, "request_id": "a04"})
    assert r.status_code == 200 and "test_code" not in r.json()["data"]
    provider.assert_called_once_with("sms.yunpian.com", timeout=settings.sms_timeout_seconds)
    method, path, body, header = provider.return_value.request.call_args.args
    assert header["Content-Type"] == "application/x-www-form-urlencoded"
    fields = parse_qs(body)
    text = fields["text"][0]
    code = text[-6:]
    assert method == "POST" and path == "/v2/sms/single_send.json"
    assert fields["mobile"] == [phone] and fields["apikey"] == ["private-provider-key"]
    assert text.startswith("【测试】注册" if purpose == "REGISTER" else "【测试】换号")
    with SessionLocal() as db:
        challenge = db.get(SmsChallenge, int(r.json()["data"]["challenge_id"]))
        assert challenge.mode == "REAL" and service.hasher.verify(challenge.verifier, code)
    assert set(r.json()["data"]) == {"challenge_id", "expires_in"}
    assert all(v not in caplog.text for v in (phone, text, "private-provider-key"))
    provider.return_value.close.assert_called_once()


@pytest.mark.parametrize(
    "status,raw",
    [
        (503, b"private upstream body"),
        (200, b'{"code":17,"msg":"private upstream body"}'),
        (200, b"not-json"),
        (200, b'{"code":false,"sid":1}'),
        (200, b'{"code":0}'),
        (200, b"[]"),
        (200, b"x" * 8193),
    ],
)
def test_provider_failure_is_sanitized_and_challenge_unusable(provider, status, raw):
    phone = number()
    response = provider.return_value.getresponse.return_value
    response.status = status
    response.read.return_value = raw
    r = client.post("auth/sms", json={"phone": phone, "purpose": "REGISTER", "request_id": "fail"})
    assert r.status_code == 503 and r.json()["error"]["code"] == "PROVIDER_UNAVAILABLE"
    assert "private" not in r.text and phone not in r.text
    with SessionLocal() as db:
        row = db.scalar(select(SmsChallenge).filter_by(phone=phone))
        assert row.mode == "PENDING" and row.consumed_at is None
    provider.return_value.request.assert_called_once()


def test_provider_timeout_and_incomplete_config(provider, monkeypatch):
    req = SmsRequest(phone=number(), purpose="REGISTER", request_id="r")
    code = SecretStr("394721")
    provider.return_value.getresponse.side_effect = TimeoutError("private upstream body")
    with pytest.raises(BusinessError) as err:
        adapter.get_sms_port().send(req, code)
    assert err.value.status == 503 and "private" not in err.value.message
    provider.return_value.close.assert_called_once()
    for template in ("", "缺少验证码", "{code}{code}"):
        monkeypatch.setattr(settings, "sms_register_template", template)
        with pytest.raises(BusinessError) as incomplete:
            adapter.get_sms_port().send(req, code)
        assert incomplete.value.code == "PROVIDER_UNAVAILABLE"
    monkeypatch.setattr(settings, "yunpian_api_key", None)
    monkeypatch.setattr(settings, "sms_register_template", "{code}")
    with pytest.raises(BusinessError):
        adapter.get_sms_port().send(req, code)
    assert provider.call_count == 1
