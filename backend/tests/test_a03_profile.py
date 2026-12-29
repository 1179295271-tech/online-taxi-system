from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter
from sqlalchemy import delete, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.manage_staff import assign
from app.modules.auth import files
from app.modules.auth.models import AuthSession, IdentityDocument, PrivateFile, SmsChallenge, UserAccount
from app.modules.auth.service import IdentityService, hasher, resolve, utcnow
from app.modules.driver.models import DriverProfile, QualificationSubmission
from app.modules.order.models import RequestDedup
from app.seed import DEMO_PASSWORD, seed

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
        password = "A03-test"
        if role == "ADMIN":
            with SessionLocal.begin() as db:
                db.add(
                    UserAccount(
                        phone=phone,
                        password_hash=hasher.hash(password),
                        role=role,
                        display_name="测试管理员",
                    )
                )
            return login(phone, password)
        challenge = client.post(
            "auth/sms", json={"phone": phone, "purpose": "REGISTER", "request_id": uuid4().hex}
        ).json()["data"]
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
    assert profile["avatar_file_id"] is None
    avatar = upload(actor, "AVATAR", picture()).json()["data"]["file_id"]
    assert (
        client.patch("me", headers=actor, json={"avatar_file_id": avatar}).json()["data"][
            "avatar_file_id"
        ]
        == avatar
    )
    other = fresh("PASSENGER")
    assert client.patch("me", headers=other, json={"avatar_file_id": avatar}).status_code == 404
    body = document(actor)
    assert client.patch("me", headers=actor, json={"avatar_file_id": body["file_id"]}).status_code == 404
    assert client.post("me/identity", headers=actor, json=body).json()["data"]["status"] == "PENDING"
    updated = client.get("me", headers=actor).json()["data"]
    assert updated["display_name"] == "新昵称" and updated["avatar_file_id"] == avatar
    assert updated["identity_status"] == "PENDING"
    with SessionLocal() as db:
        principal = resolve(db, actor["Authorization"].split()[1])
        assert IdentityService.require_identity(db, principal).role == "PASSENGER"


def document(actor, driver=False):
    body = {
        "real_name": "测试姓名",
        "document_type": "PASSPORT",
        "document_number": "DEMO12345",
        "file_id": upload(actor, "IDENTITY", picture()).json()["data"]["file_id"],
        "back_file_id": upload(actor, "IDENTITY", picture("JPEG")).json()["data"]["file_id"],
    }
    if driver:
        body["driving_file_id"] = upload(actor, "DRIVING", pdf()).json()["data"]["file_id"]
        body["vehicle_file_id"] = upload(actor, "VEHICLE", picture()).json()["data"]["file_id"]
        body["portrait_file_id"] = upload(actor, "PORTRAIT", picture()).json()["data"]["file_id"]
    return body


def pdf():
    stream = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(stream)
    return stream.getvalue()


def test_private_files(fresh):
    driver = fresh("DRIVER")
    for data in (b"not an image", picture()[:30]):
        assert upload(driver, "IDENTITY", data).status_code == 422
    assert upload(driver, "IDENTITY", b"x" * (files.MAX_BYTES + 1)).status_code == 413
    for purpose in ("PORTRAIT", "AVATAR", "EVIDENCE"):
        assert upload(driver, purpose, pdf()).status_code == 422
    assert upload(driver, "DRIVING", b"%PDF-not-a-document").status_code == 422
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
            "me/identity", headers=driver, json=document(driver, True) | {"file_id": result["file_id"]}
        ).status_code
        == 404
    )


def test_driver_review_versions_and_access(fresh):
    driver = fresh("DRIVER")
    other = fresh("DRIVER")
    admin = login("19900000003")
    body = document(driver, True)
    file_id = body["file_id"]
    for field in ("driving_file_id", "vehicle_file_id"):
        assert client.post("me/identity", headers=driver, json=body | {field: None}).status_code == 422
        assert (
            client.post("me/identity", headers=driver, json=body | {field: file_id}).status_code == 404
        )
    for name in ("李", "李3", "李 明", "123465", "John", "陈😀"):
        assert (
            client.post("me/identity", headers=driver, json=body | {"real_name": name}).status_code
            == 422
        )
    assert client.patch("me", headers=driver, json={"display_name": "自选昵称"}).status_code == 403
    assert (
        client.post("me/identity", headers=driver, json=body | {"portrait_file_id": None}).status_code
        == 422
    )
    assert (
        client.post("me/identity", headers=driver, json=body | {"back_file_id": file_id}).status_code
        == 422
    )
    assert (
        client.post(
            "me/identity", headers=driver, json=body | {"document_type": "RESIDENT_ID"}
        ).status_code
        == 422
    )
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
    for image in (
        file_id,
        body["back_file_id"],
        body["portrait_file_id"],
        body["driving_file_id"],
        body["vehicle_file_id"],
    ):
        assert client.get("files/" + image, headers=admin).status_code == 200
        assert client.get("files/" + image, headers=other).status_code == 404
    electronic = client.get("files/" + body["driving_file_id"], headers=admin)
    assert electronic.headers["content-type"] == "application/pdf" and electronic.content.startswith(
        b"%PDF-"
    )
    result = client.get("me", headers=driver)
    assert result.json()["data"]["display_name"] == body["real_name"]
    assert result.json()["data"]["avatar_file_id"] == body["portrait_file_id"]
    assert body["document_number"] not in result.text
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


def test_legacy_pending_driver_can_complete_documents(fresh):
    driver = fresh("DRIVER")
    old_file = upload(driver, "IDENTITY", picture()).json()["data"]["file_id"]
    with SessionLocal.begin() as db:
        principal = resolve(db, driver["Authorization"].split()[1])
        principal.account.real_name = "历史司机"
        old = QualificationSubmission(
            account_id=principal.account.id,
            material_type="IDENTITY",
            file_id=int(old_file),
            version_no=1,
            status="PENDING",
        )
        db.add(old)
        db.flush()
        old_id = old.id
    before = client.get("me", headers=driver).json()["data"]
    assert before["identity_review"]["submission_id"] == str(old_id)
    assert before["avatar_file_id"] is None and not before["identity_details_complete"]
    body = document(driver, True)
    new = client.post("me/identity", headers=driver, json=body).json()["data"]
    assert new["submission_id"] != str(old_id)
    after = client.get("me", headers=driver).json()["data"]
    assert after["identity_details_complete"] and after["identity_status"] == "PENDING"
    with SessionLocal() as db:
        assert db.get(QualificationSubmission, old_id).file_id == int(old_file)
        assert db.get(QualificationSubmission, int(new["submission_id"])).version_no == 2


def test_previous_driver_version_can_supply_licenses(fresh):
    driver = fresh("DRIVER")
    body = document(driver, True)
    original = client.post("me/identity", headers=driver, json=body).json()["data"]["submission_id"]
    with SessionLocal.begin() as db:
        doc = db.get(IdentityDocument, int(original))
        doc.driving_file_id = doc.vehicle_file_id = None
    assert not client.get("me", headers=driver).json()["data"]["identity_details_complete"]
    second = client.post("me/identity", headers=driver, json=body).json()["data"]["submission_id"]
    assert original != second
    assert client.get("me", headers=driver).json()["data"]["identity_details_complete"]


@pytest.mark.parametrize("role", ["PASSENGER", "DRIVER", "ADMIN"])
def test_phone_change_verifies_new_number_and_moves_login(fresh, role):
    owner = fresh(role)
    other = fresh("PASSENGER")
    with SessionLocal() as db:
        account = resolve(db, owner["Authorization"].split()[1]).account
        old, account_id = account.phone, account.id
    new = "183" + str(uuid4().int)[:8]
    request = {"phone": new, "request_id": uuid4().hex}
    route = "me/phone/sms"
    try:
        assert client.post(route, json=request).status_code == 401
        assert client.post(route, headers=owner, json=request | {"phone": "1234"}).status_code == 422
        assert client.post(route, headers=owner, json=request | {"phone": old}).status_code == 409
        challenge = client.post(route, headers=owner, json=request).json()["data"]
        assert client.post(route, headers=owner, json=request).status_code == 429
        change = {
            "phone": new,
            "challenge_id": challenge["challenge_id"],
            "code": challenge["test_code"],
        }

        def apply(actor, fields):
            return client.patch("me", headers=actor, json={"phone_change": fields})

        assert apply(other, change).status_code == 422
        assert (
            apply(
                owner, change | {"code": "000001" if change["code"] == "000000" else "000000"}
            ).status_code
            == 422
        )
        assert apply(owner, change | {"phone": "123"}).status_code == 422
        register_code = client.post("auth/sms", json=request | {"purpose": "REGISTER"}).json()["data"]
        assert (
            apply(
                owner,
                change
                | {"challenge_id": register_code["challenge_id"], "code": register_code["test_code"]},
            ).status_code
            == 422
        )
        assert login(old, "A03-test")
        saved = apply(owner, change)
        assert saved.status_code == 200 and saved.json()["data"]["phone"] == new[:3] + "****" + new[-4:]
        assert client.post("auth/logout", headers=owner).status_code == 200
        assert client.post("auth/login", json={"phone": old, "password": "A03-test"}).status_code == 401
        current = client.get("me", headers=login(new, "A03-test")).json()["data"]
        assert current["id"] == str(account_id) and current["role"] == role
        with SessionLocal() as db:
            assert db.get(SmsChallenge, int(change["challenge_id"])).consumed_at
    finally:
        with SessionLocal.begin() as db:
            db.get(UserAccount, account_id).phone = old
            db.execute(delete(SmsChallenge).where(SmsChallenge.phone == new))
            db.execute(delete(RequestDedup).where(RequestDedup.account_scope == new))


def test_reseeding_preserves_demo_login_after_phone_change():
    # conftest creates an isolated SQLite database for this suite.
    original = "19900000003"
    new = "183" + str(uuid4().int)[:8]
    admin = login(original)
    challenge = client.post(
        "me/phone/sms", headers=admin, json={"phone": new, "request_id": uuid4().hex}
    ).json()["data"]
    response = client.patch(
        "me",
        headers=admin,
        json={
            "phone_change": {
                "phone": new,
                "challenge_id": challenge["challenge_id"],
                "code": challenge["test_code"],
            }
        },
    )
    assert response.status_code == 200
    account_id = int(response.json()["data"]["id"])
    try:
        seed()
        assert (
            client.post("auth/login", json={"phone": original, "password": DEMO_PASSWORD}).status_code
            == 401
        )
        assert client.get("me", headers=login(new)).json()["data"]["id"] == str(account_id)
    finally:
        with SessionLocal.begin() as db:
            db.execute(
                delete(UserAccount).where(UserAccount.phone == original, UserAccount.id != account_id)
            )
            db.get(UserAccount, account_id).phone = original
            db.execute(delete(SmsChallenge).where(SmsChallenge.phone == new))
            db.execute(delete(RequestDedup).where(RequestDedup.account_scope == new))


def test_admin_staff_is_system_managed(fresh):
    admin = fresh("ADMIN")
    profile = client.get("me", headers=admin).json()["data"]
    account_id = int(profile["id"])
    assert profile["employee_no"] == f"ADM-{account_id:06d}"
    assert profile["department"] == "平台运营部"
    avatar = upload(admin, "AVATAR", picture()).json()["data"]["file_id"]
    assert (
        client.patch(
            "me", headers=admin, json={"avatar_file_id": avatar, "display_name": "新昵称"}
        ).status_code
        == 200
    )
    for update in ({"employee_no": "X1"}, {"department": "自选部门"}):
        assert client.patch("me", headers=admin, json=update).status_code == 422
    assert client.get("me", headers=admin).json()["data"] == profile | {
        "avatar_file_id": avatar,
        "display_name": "新昵称",
    }
    with SessionLocal.begin() as db:
        assign(db, account_id, "客服部", "OPS-101")
    updated = client.get("me", headers=admin).json()["data"]
    assert (updated["department"], updated["employee_no"]) == ("客服部", "OPS-101")
    passenger = client.get("me", headers=login("19900000001")).json()["data"]
    assert passenger["department"] is None and passenger["employee_no"] is None
