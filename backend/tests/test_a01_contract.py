import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.core.http import BusinessError, ErrorResponse, Result
from app.db.session import SessionLocal, get_db
from app.main import app
from app.modules.auth.contracts import PrivateFileInfo, SmsChallengeInfo, SmsRequest
from app.modules.auth.models import UserAccount
from app.modules.auth.schemas import IdentityInfo
from app.modules.auth.service import IdentityService, resolve, utcnow
from app.seed import DEMO_PASSWORD


def test_consumer_examples():
    examples = json.loads((Path(__file__).parent / "fixtures/a01.json").read_text("utf8"))
    for name, model in {
        "current_user": IdentityInfo,
        "sms_request": SmsRequest,
        "sms_success": Result[SmsChallengeInfo],
        "sms_limited": ErrorResponse,
        "file_uploaded": Result[PrivateFileInfo],
        "file_unavailable": ErrorResponse,
    }.items():
        model.model_validate(examples[name])


def test_http_errors_match_exported_contract():
    client = TestClient(app)
    paths = app.openapi()["paths"]
    for path, method, params, status, code in [
        ("/api/v1/me", "get", {}, 401, "SESSION_EXPIRED"),
        ("/api/v1/auth/login", "post", {"json": {}}, 422, "INVALID_ARGUMENT"),
    ]:
        response = client.request(method, path, **params)
        assert response.status_code == status
        err = ErrorResponse.model_validate(response.json()).error
        assert err.code == code
        assert err.trace_id == response.headers["X-Trace-Id"]
        contract = paths[path][method]["responses"][str(status)]
        assert (
            contract["content"]["application/json"]["schema"]["$ref"]
            == "#/components/schemas/ErrorResponse"
        )
        assert "X-Trace-Id" in contract["headers"]
    assert ["body", "phone"] in err.details
    assert "HTTPValidationError" not in app.openapi()["components"]["schemas"]


@pytest.mark.parametrize("role", ["PASSENGER", "DRIVER", "ADMIN"])
def test_identity_snapshot_and_expiry(role):
    with SessionLocal() as db:
        account = db.scalar(select(UserAccount).filter_by(role=role))
        reply = TestClient(app).post(
            "/api/v1/auth/login", json={"phone": account.phone, "password": DEMO_PASSWORD}
        )
        token = reply.json()["data"]["access_token"]
        principal = resolve(db, token)
        identity = IdentityService.require_identity(db, principal)
        assert identity.role == role and identity.account_id == str(account.id)
        principal.account.identity_status = "PENDING"
        db.flush()
        if role == "PASSENGER":
            assert IdentityService.require_identity(db, principal).role == role
        else:
            with pytest.raises(BusinessError) as denied:
                IdentityService.require_identity(db, principal)
            assert (denied.value.status, denied.value.code) == (403, "IDENTITY_REQUIRED")
        assert IdentityService.current_user(db, principal).identity_status == (
            "NOT_REQUIRED" if role == "PASSENGER" else "PENDING"
        )
        principal.session.expires_at = utcnow() - timedelta(seconds=1)
        db.flush()
        with pytest.raises(BusinessError) as expired:
            IdentityService.current_user(db, principal)
        assert (expired.value.status, expired.value.code) == (401, "SESSION_EXPIRED")


def test_health_database_failure_matches_published_contract(monkeypatch):
    def unavailable():
        raise SQLAlchemyError("fixture: database unavailable")

    monkeypatch.setitem(app.dependency_overrides, get_db, unavailable)
    r = TestClient(app).get("/api/v1/health")
    assert r.status_code == 503
    error = ErrorResponse.model_validate(r.json()).error
    assert error.code == "DATABASE_UNAVAILABLE" and error.details is None
    assert error.trace_id == r.headers["X-Trace-Id"]
    assert "fixture:" not in r.text
    spec = json.loads((Path(__file__).resolve().parents[2] / "docs/api/openapi.json").read_text("utf8"))
    assert spec == app.openapi()
    declared = spec["paths"]["/api/v1/health"]["get"]["responses"]["503"]
    assert (
        declared["content"]["application/json"]["schema"]["$ref"] == "#/components/schemas/ErrorResponse"
    )


def test_logout_revokes_only_the_current_session():
    client = TestClient(app)
    login = {"phone": "19900000001", "password": DEMO_PASSWORD}

    def new_session():
        reply = client.post("/api/v1/auth/login", json=login)
        assert reply.status_code == 200
        return {"Authorization": "Bearer " + reply.json()["data"]["access_token"]}

    first, second = new_session(), new_session()
    logout = client.post("/api/v1/auth/logout", headers=first)
    assert logout.status_code == 200
    assert logout.json() == {"data": True, "trace_id": logout.headers["X-Trace-Id"]}
    repeat = client.post("/api/v1/auth/logout", headers=first)
    assert repeat.status_code == 401
    error = ErrorResponse.model_validate(repeat.json()).error
    assert error.code == "SESSION_EXPIRED" and error.trace_id == repeat.headers["X-Trace-Id"]
    assert client.get("/api/v1/me", headers=second).status_code == 200
