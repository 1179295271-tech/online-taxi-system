from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.auth import files
from app.modules.auth.models import AuthSession, PrivateFile, SmsChallenge, UserAccount
from app.modules.auth.service import IdentityService, resolve, utcnow
from app.modules.driver.models import DriverProfile, QualificationSubmission
from app.modules.order.models import RequestDedup
from app.seed import DEMO_PASSWORD

client = TestClient(app, base_url="http://testserver/api/v1/")


def login(phone, password=DEMO_PASSWORD):
    token = client.post("auth/login", json={"phone": phone, "password": password}).json()["data"][
        "access_token"
    ]
    return {"Authorization": "Bearer " + token}


@pytest.fixture
def fresh():
    phones = []

    def register(role):
        phone = "181" + str(uuid4().int)[:8]
        phones.append(phone)
        challenge = client.post(
            "auth/sms", json={"phone": phone, "purpose": "REGISTER", "request_id": uuid4().hex}
        ).json()["data"]
        password = "A03-test"
        assert (
            client.post(
                "auth/register",
                json={
                    "phone": phone,
                    "password": password,
                    "role": role,
                    "challenge_id": challenge["challenge_id"],
                    "code": challenge["test_code"],
                },
            ).status_code
            == 201
        )
        return login(phone, password)

    yield register
    with SessionLocal.begin() as db:
        ids = select(UserAccount.id).where(UserAccount.phone.in_(phones))
        for model in (QualificationSubmission, DriverProfile, AuthSession):
            db.execute(delete(model).where(model.account_id.in_(ids)))
        db.execute(delete(PrivateFile).where(PrivateFile.owner_id.in_(ids)))
        db.execute(delete(UserAccount).where(UserAccount.phone.in_(phones)))
        db.execute(delete(SmsChallenge).where(SmsChallenge.phone.in_(phones)))
        db.execute(delete(RequestDedup).where(RequestDedup.account_scope.in_(phones)))


def picture(fmt="PNG"):
    image = BytesIO()
    Image.new("RGB", (8, 8)).save(image, format=fmt)
    return image.getvalue()


def upload(actor, purpose, data):
    return client.post(
        "files",
        headers=actor,
        data={"purpose": purpose},
        files={"file": ("image", data, "application/octet-stream")},
    )


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "private_file_root", tmp_path)


def test_passenger_profile_without_identity(fresh):
    actor = fresh("PASSENGER")
    profile = client.get("me", headers=actor).json()["data"]
    assert profile["identity_status"] == "NOT_REQUIRED" and profile["identity_review"] is None
    assert "*" in profile["phone"]
    for update in (
        {"display_name": " "},
        {"display_name": "非法", "role": "ADMIN"},
        {"identity_status": "APPROVED"},
    ):
        assert client.patch("me", headers=actor, json=update).status_code == 422
    assert client.patch("me", headers=actor, json={"display_name": "  新昵称  "}).status_code == 200
    assert client.get("me", headers=actor).json()["data"]["display_name"] == "新昵称"
    assert client.get("me/contacts", headers=actor).status_code == 200
    assert upload(actor, "IDENTITY", picture()).status_code == 403
    evidence = upload(actor, "EVIDENCE", picture()).json()["data"]["file_id"]
    assert (
        client.post(
            "me/identity", headers=actor, json={"file_id": evidence, "real_name": "测试"}
        ).status_code
        == 403
    )


def test_private_files(fresh):
    driver = fresh("DRIVER")
    for data in (b"not an image", picture()[:30]):
        assert upload(driver, "IDENTITY", data).status_code == 422
    assert upload(driver, "IDENTITY", b"x" * (files.MAX_BYTES + 1)).status_code == 413
    data = picture("JPEG")
    result = upload(driver, "VEHICLE", data).json()["data"]
    assert result["size_bytes"] == len(data) and result["mime_type"] == "image/jpeg"
    path = "files/" + result["file_id"]
    r = client.get(path, headers=driver)
    assert r.content == data and r.headers["content-type"] == "image/jpeg"
    assert "no-store" in r.headers["cache-control"]
    assert client.get(path).status_code == 401
    for other in (fresh("DRIVER"), login("19900000003")):
        for url in (path, "files/999999999"):
            r = client.get(url, headers=other)
            assert (r.status_code, r.json()["error"]["code"]) == (404, "RESOURCE_NOT_FOUND")
    assert (
        client.post(
            "me/identity", headers=driver, json={"file_id": result["file_id"], "real_name": "测试"}
        ).status_code
        == 404
    )


def test_driver_review_versions_and_access(fresh):
    driver = fresh("DRIVER")
    other = fresh("DRIVER")
    admin = login("19900000003")
    file_id = upload(driver, "IDENTITY", picture()).json()["data"]["file_id"]
    body = {"file_id": file_id, "real_name": "司机甲"}
    assert client.post("me/identity", headers=other, json=body).status_code == 404

    def submit():
        return client.post("me/identity", headers=driver, json=body).json()["data"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: submit(), range(2)))
    first = results[0]
    assert results[1] == first and first["status"] == "PENDING"
    assert (
        client.post("me/identity", headers=driver, json=body | {"real_name": "司机乙"}).status_code
        == 409
    )
    assert client.get("me", headers=driver).json()["data"]["identity_review"] == first
    with SessionLocal.begin() as db:
        row = db.get(QualificationSubmission, int(first["submission_id"]))
        row.reviewer_id = db.scalar(select(UserAccount.id).filter_by(role="ADMIN"))
        assert row.version_no == 1
    assert client.get("files/" + file_id, headers=admin).status_code == 200
    with SessionLocal.begin() as db:
        row = db.get(QualificationSubmission, int(first["submission_id"]))
        row.status, row.opinion, row.reviewed_at = "REJECTED", "请上传清晰图片", utcnow()
    profile = client.get("me", headers=driver).json()["data"]
    assert (
        profile["identity_status"] == "REJECTED"
        and profile["identity_review"]["opinion"] == "请上传清晰图片"
    )
    body["file_id"] = upload(driver, "IDENTITY", picture("JPEG")).json()["data"]["file_id"]
    second = submit()
    assert first["submission_id"] != second["submission_id"]
    with SessionLocal.begin() as db:
        row = db.get(QualificationSubmission, int(second["submission_id"]))
        assert row.version_no == 2
        row.status, row.reviewed_at = "APPROVED", utcnow()
        row.reviewer_id = db.scalar(select(UserAccount.id).filter_by(role="ADMIN"))
    assert client.get("me", headers=driver).json()["data"]["identity_status"] == "APPROVED"
    with SessionLocal() as db:
        principal = resolve(db, driver["Authorization"].split()[1])
        assert IdentityService.require_identity(db, principal).identity_status == "APPROVED"
    assert client.post("me/identity", headers=driver, json=body).status_code == 409
