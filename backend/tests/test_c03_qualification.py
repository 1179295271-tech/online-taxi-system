"""C03 qualification review, driver materials and admin account management."""

from datetime import UTC, datetime
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.admin.models import AuditEvent
from app.modules.auth.models import (
    AuthSession,
    IdentityDocument,
    PrivateFile,
    SmsChallenge,
    UserAccount,
)
from app.modules.auth.service import hasher
from app.modules.driver.models import DriverProfile, QualificationSubmission, Vehicle
from app.modules.driver.service import driver_eligibility
from app.modules.order.models import RequestDedup
from app.modules.order.ports import EligibilityRequest
from app.seed import DEMO_PASSWORD

client = TestClient(app, base_url="http://testserver/api/v1/")


def login(phone, password=DEMO_PASSWORD):
    r = client.post("auth/login", json={"phone": phone, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["data"]["access_token"]}


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "private_file_root", tmp_path)


@pytest.fixture
def fresh():
    phones = []

    def register(role):
        phone = "182" + str(uuid4().int)[:8]
        phones.append(phone)
        password = "C03-test"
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
            return login(phone, password), phone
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
        return login(phone, password), phone

    yield register
    with SessionLocal.begin() as db:
        ids = select(UserAccount.id).where(UserAccount.phone.in_(phones))
        submission_ids = select(QualificationSubmission.id).where(
            QualificationSubmission.account_id.in_(ids)
        )
        db.execute(delete(IdentityDocument).where(IdentityDocument.submission_id.in_(submission_ids)))
        db.execute(delete(QualificationSubmission).where(QualificationSubmission.account_id.in_(ids)))
        driver_ids = select(DriverProfile.id).where(DriverProfile.account_id.in_(ids))
        db.execute(delete(Vehicle).where(Vehicle.driver_id.in_(driver_ids)))
        db.execute(delete(DriverProfile).where(DriverProfile.account_id.in_(ids)))
        db.execute(delete(AuthSession).where(AuthSession.account_id.in_(ids)))
        db.execute(delete(AuditEvent).where(AuditEvent.actor_id.in_(ids)))
        db.execute(delete(PrivateFile).where(PrivateFile.owner_id.in_(ids)))
        db.execute(delete(UserAccount).where(UserAccount.phone.in_(phones)))
        db.execute(delete(SmsChallenge).where(SmsChallenge.phone.in_(phones)))
        db.execute(delete(RequestDedup).where(RequestDedup.account_scope.in_(phones)))


def picture(fmt="PNG"):
    image = BytesIO()
    Image.new("RGB", (8, 8)).save(image, format=fmt)
    return image.getvalue()


def upload(actor, purpose, data=None):
    return client.post(
        "files",
        headers=actor,
        data={"purpose": purpose},
        files={"file": ("image", data or picture(), "application/octet-stream")},
    )


def identity_body(actor, driver=True):
    body = {
        "real_name": "测试姓名",
        "document_type": "PASSPORT",
        "document_number": "DEMO12345",
        "file_id": upload(actor, "IDENTITY").json()["data"]["file_id"],
        "back_file_id": upload(actor, "IDENTITY", picture("JPEG")).json()["data"]["file_id"],
    }
    if driver:
        body["portrait_file_id"] = upload(actor, "PORTRAIT").json()["data"]["file_id"]
        body["driving_file_id"] = upload(actor, "DRIVING").json()["data"]["file_id"]
        body["vehicle_file_id"] = upload(actor, "VEHICLE").json()["data"]["file_id"]
    return body


def submit_identity(actor, driver=True):
    r = client.post("me/identity", headers=actor, json=identity_body(actor, driver))
    assert r.status_code == 200, r.text
    return r.json()["data"]["submission_id"]


def test_seeded_driver_profile_and_role_guard():
    driver = login("19900000002")
    r = client.get("drivers/me", headers=driver)
    assert r.status_code == 200, r.text
    profile = r.json()["data"]
    assert profile["qualification_status"] == "APPROVED"
    assert profile["online"] is False and profile["active_vehicle_id"] is None
    assert [v["plate_no"] for v in profile["vehicles"]] == ["津A·TEST1"]
    assert profile["vehicles"][0]["approval_status"] == "APPROVED"
    assert client.get("drivers/me", headers=login("19900000001")).status_code == 403
    assert client.get("drivers/me").status_code == 401


def test_driver_identity_review_flow(fresh):
    driver, _ = fresh("DRIVER")
    admin, _ = fresh("ADMIN")
    submission_id = submit_identity(driver)
    pending = client.get("admin/qualifications", headers=admin, params={"status": "PENDING"})
    assert pending.status_code == 200
    items = pending.json()["data"]["items"]
    row = next(item for item in items if item["id"] == submission_id)
    assert row["status"] == "PENDING" and row["reviewer_id"] is None
    assert client.post(f"admin/qualifications/{submission_id}/claim", headers=admin).status_code == 200
    other_admin, _ = fresh("ADMIN")
    assert (
        client.post(f"admin/qualifications/{submission_id}/claim", headers=other_admin).status_code
        == 409
    )
    body = {
        "submission_id": submission_id,
        "version_no": 1,
        "decision": "APPROVED",
        "opinion": "材料清晰",
    }
    r = client.post("admin/qualifications", headers=admin, json=body)
    assert r.status_code == 200, r.text
    result = r.json()["data"]
    assert result["submission"]["status"] == "APPROVED"
    assert result["submission"]["reviewer_id"] and result["submission"]["reviewed_at"]
    assert result["identity_status"] == "APPROVED"
    assert result["driver_qualification_status"] == "APPROVED"
    assert result["vehicle_approval_status"] is None
    profile = client.get("drivers/me", headers=driver).json()["data"]
    assert profile["qualification_status"] == "APPROVED"
    assert profile["review_summary"][0]["material_type"] == "IDENTITY"
    assert profile["review_summary"][0]["opinion"] == "材料清晰"
    assert client.get("me", headers=driver).json()["data"]["identity_status"] == "APPROVED"
    assert client.post("admin/qualifications", headers=admin, json=body).status_code == 409
    with SessionLocal() as db:
        audit = db.scalar(
            select(AuditEvent).filter_by(
                object_type="QUALIFICATION_SUBMISSION",
                object_id=submission_id,
                action="REVIEW_APPROVED",
            )
        )
        assert audit is not None and audit.reason == "材料清晰"


def test_review_reject_paths_and_version_conflict(fresh):
    driver, _ = fresh("DRIVER")
    admin, _ = fresh("ADMIN")
    submission_id = submit_identity(driver)
    wrong_version = {"submission_id": submission_id, "version_no": 2, "decision": "APPROVED"}
    r = client.post("admin/qualifications", headers=admin, json=wrong_version)
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CONFLICT"
    no_opinion = {"submission_id": submission_id, "version_no": 1, "decision": "REJECTED"}
    assert client.post("admin/qualifications", headers=admin, json=no_opinion).status_code == 422
    reject = no_opinion | {"opinion": "材料模糊，请重拍"}
    r = client.post("admin/qualifications", headers=admin, json=reject)
    assert r.status_code == 200, r.text
    result = r.json()["data"]
    assert result["submission"]["status"] == "REJECTED"
    assert result["identity_status"] == "REJECTED"
    assert result["driver_qualification_status"] == "REJECTED"
    profile = client.get("drivers/me", headers=driver).json()["data"]
    assert profile["qualification_status"] == "REJECTED"
    assert profile["review_summary"][0]["opinion"] == "材料模糊，请重拍"
    assert client.post("admin/qualifications", headers=admin, json=reject).status_code == 409


def test_incomplete_identity_cannot_be_approved(fresh):
    driver, phone = fresh("DRIVER")
    admin, _ = fresh("ADMIN")
    file_id = upload(driver, "IDENTITY").json()["data"]["file_id"]
    with SessionLocal.begin() as db:
        account_id = db.scalar(select(UserAccount.id).filter_by(phone=phone))
        row = QualificationSubmission(
            account_id=account_id,
            material_type="IDENTITY",
            file_id=int(file_id),
            version_no=1,
            status="PENDING",
        )
        db.add(row)
        db.flush()
        submission_id = str(row.id)
    r = client.post(
        "admin/qualifications",
        headers=admin,
        json={"submission_id": submission_id, "version_no": 1, "decision": "APPROVED"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "STATE_CONFLICT"


def test_passenger_identity_review_updates_account(fresh):
    passenger, _ = fresh("PASSENGER")
    admin, _ = fresh("ADMIN")
    submission_id = submit_identity(passenger, driver=False)
    r = client.post(
        "admin/qualifications",
        headers=admin,
        json={"submission_id": submission_id, "version_no": 1, "decision": "APPROVED"},
    )
    assert r.status_code == 200, r.text
    result = r.json()["data"]
    assert result["identity_status"] == "APPROVED"
    assert result["driver_qualification_status"] is None
    assert result["vehicle_approval_status"] is None
    assert client.get("me", headers=passenger).json()["data"]["identity_status"] == "APPROVED"


def test_driver_materials_submit_and_review(fresh):
    driver, _ = fresh("DRIVER")
    other_driver, _ = fresh("DRIVER")
    admin, _ = fresh("ADMIN")
    other_file = upload(other_driver, "DRIVING").json()["data"]["file_id"]
    stolen = {"material_type": "DRIVING", "file_id": other_file}
    assert client.post("drivers/me/materials", headers=driver, json=stolen).status_code == 404
    driving_file = upload(driver, "DRIVING").json()["data"]["file_id"]
    r = client.post(
        "drivers/me/materials",
        headers=driver,
        json={"material_type": "DRIVING", "file_id": driving_file},
    )
    assert r.status_code == 201, r.text
    first = r.json()["data"]
    assert first["status"] == "PENDING" and first["version_no"] == 1
    assert first["reviewer_id"] is None
    again = client.post(
        "drivers/me/materials",
        headers=driver,
        json={"material_type": "DRIVING", "file_id": driving_file},
    )
    assert again.json()["data"]["version_no"] == 2
    identity_here = {"material_type": "IDENTITY", "file_id": driving_file}
    assert client.post("drivers/me/materials", headers=driver, json=identity_here).status_code == 422
    vehicle_file = upload(driver, "VEHICLE").json()["data"]["file_id"]
    vehicle_body = {
        "material_type": "VEHICLE",
        "file_id": vehicle_file,
        "vehicle": {"plate_no": "津B·C0301", "vehicle_type_id": "1"},
    }
    r = client.post("drivers/me/materials", headers=driver, json=vehicle_body)
    assert r.status_code == 201, r.text
    vehicle_sub = r.json()["data"]
    assert vehicle_sub["vehicle_id"] is not None and vehicle_sub["status"] == "PENDING"
    other_vehicle_file = upload(other_driver, "VEHICLE").json()["data"]["file_id"]
    conflict = client.post(
        "drivers/me/materials",
        headers=other_driver,
        json=vehicle_body | {"file_id": other_vehicle_file},
    )
    assert conflict.status_code == 409 and conflict.json()["error"]["code"] == "PLATE_IN_USE"
    listing = client.get("drivers/me/materials", headers=driver).json()["data"]
    assert listing["total"] == 3 and listing["page"] == 1 and listing["page_size"] == 20
    vehicles_only = client.get(
        "drivers/me/materials", headers=driver, params={"material_type": "VEHICLE"}
    ).json()["data"]
    assert [item["id"] for item in vehicles_only["items"]] == [vehicle_sub["id"]]
    assert client.get("drivers/me/materials", headers=other_driver).json()["data"]["total"] == 0
    assert client.get("drivers/me/materials", headers=login("19900000001")).status_code == 403
    profile = client.get("drivers/me", headers=driver).json()["data"]
    assert [v["approval_status"] for v in profile["vehicles"]] == ["PENDING"]
    listed = client.get(
        "admin/qualifications",
        headers=admin,
        params={"material_type": "VEHICLE", "role": "DRIVER"},
    ).json()["data"]
    assert vehicle_sub["id"] in [item["id"] for item in listed["items"]]
    r = client.post(
        "admin/qualifications",
        headers=admin,
        json={"submission_id": vehicle_sub["id"], "version_no": 1, "decision": "APPROVED"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"]["vehicle_approval_status"] == "APPROVED"
    profile = client.get("drivers/me", headers=driver).json()["data"]
    assert [v["approval_status"] for v in profile["vehicles"]] == ["APPROVED"]


def test_admin_accounts_list_detail_and_disable(fresh):
    admin, _ = fresh("ADMIN")
    driver, driver_phone = fresh("DRIVER")
    r = client.get("admin/accounts", headers=admin, params={"keyword": driver_phone})
    assert r.status_code == 200
    data = r.json()["data"]
    assert data["total"] == 1
    item = data["items"][0]
    assert item["role"] == "DRIVER" and item["status"] == "ACTIVE"
    assert item["phone_masked"] == driver_phone[:3] + "****" + driver_phone[-4:]
    detail = client.get(f"admin/accounts/{item['id']}", headers=admin)
    assert detail.status_code == 200
    detail_data = detail.json()["data"]
    assert detail_data["driver_id"] is not None
    assert detail_data["qualification_status"] == "PENDING"
    assert detail_data["online"] is False
    assert client.get("admin/accounts/99999999", headers=admin).status_code == 404
    assert client.get("admin/accounts", headers=driver).status_code == 403
    assert client.get("admin/accounts", headers=admin, params={"page_size": 101}).status_code == 422
    r = client.patch(
        f"admin/accounts/{item['id']}",
        headers=admin,
        json={"status": "DISABLED", "reason": "违规测试"},
    )
    assert r.status_code == 200, r.text
    result = r.json()["data"]
    assert result["status"] == "DISABLED" and result["audit_id"]
    assert client.get("me", headers=driver).status_code == 401
    listed = client.get("admin/accounts", headers=admin, params={"status": "DISABLED"}).json()["data"]
    assert item["id"] in [row["id"] for row in listed["items"]]
    with SessionLocal() as db:
        audit = db.scalar(select(AuditEvent).filter_by(object_type="USER_ACCOUNT", object_id=item["id"]))
        assert audit is not None and audit.reason == "违规测试"
    back = client.patch(
        f"admin/accounts/{item['id']}",
        headers=admin,
        json={"status": "ACTIVE", "reason": "解除"},
    )
    assert back.status_code == 200
    assert login(driver_phone, "C03-test") is not None


def test_driver_eligibility_inspect_uses_current_state():
    with SessionLocal() as db:
        driver = db.scalar(
            select(DriverProfile)
            .join(UserAccount, UserAccount.id == DriverProfile.account_id)
            .filter(UserAccount.phone == "19900000002")
        )
        vehicle = db.scalar(select(Vehicle).filter_by(driver_id=driver.id))
        request = EligibilityRequest(
            driver_id=str(driver.id),
            vehicle_type_id=str(vehicle.vehicle_type_id),
            interval_start=datetime(2027, 1, 2, 0, tzinfo=UTC),
            interval_end=datetime(2027, 1, 2, 1, tzinfo=UTC),
        )
        result = driver_eligibility.inspect(db, request)
        assert not result.eligible
        assert "DRIVER_OFFLINE" in result.reason_codes
        assert "VEHICLE_UNAVAILABLE" in result.reason_codes
        driver.online = True
        driver.active_vehicle_id = vehicle.id
        db.commit()
        try:
            eligible = driver_eligibility.inspect(db, request)
            assert eligible.eligible and eligible.vehicle_id == str(vehicle.id)
            assert eligible.reason_codes == []
            wrong_type = request.model_copy(update={"vehicle_type_id": "999"})
            assert "VEHICLE_UNAVAILABLE" in driver_eligibility.inspect(db, wrong_type).reason_codes
        finally:
            driver.online = False
            driver.active_vehicle_id = None
            db.commit()
