import json
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.http import BusinessError, ErrorResponse, Result
from app.db.session import SessionLocal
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
        with pytest.raises(BusinessError) as denied:
            IdentityService.require_identity(db, principal)
        assert (denied.value.status, denied.value.code) == (403, "IDENTITY_REQUIRED")
        assert IdentityService.current_user(db, principal).identity_status == "PENDING"
        principal.session.expires_at = utcnow() - timedelta(seconds=1)
        db.flush()
        with pytest.raises(BusinessError) as expired:
            IdentityService.current_user(db, principal)
        assert (expired.value.status, expired.value.code) == (401, "SESSION_EXPIRED")
