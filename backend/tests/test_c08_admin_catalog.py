"""C08 平台配置：车型/车辆维护、计价版本发布与试算、优惠活动与可用优惠目录。"""

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import delete, select, update

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.admin.models import (
    AuditEvent,
    PricingRuleVersion,
    Promotion,
    PromotionVersion,
    VehicleType,
)
from app.modules.admin.service import PromotionRuleUnavailable, rule_catalog
from app.modules.auth.models import (
    AuthSession,
    IdentityDocument,
    PrivateFile,
    SmsChallenge,
    UserAccount,
)
from app.modules.auth.service import hasher
from app.modules.driver.models import DriverProfile, QualificationSubmission, Vehicle
from app.modules.order.models import PromotionQuota, RequestDedup
from app.seed import DEMO_PASSWORD

client = TestClient(app, base_url="http://testserver/api/v1/")
BJ = timezone(timedelta(hours=8))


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
        phone = "183" + str(uuid4().int)[:8]
        phones.append(phone)
        password = "C08-test"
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
        db.execute(delete(PromotionQuota).where(PromotionQuota.account_id.in_(ids)))
        db.execute(delete(Vehicle).where(Vehicle.driver_id.in_(driver_ids)))
        db.execute(delete(DriverProfile).where(DriverProfile.account_id.in_(ids)))
        db.execute(delete(AuthSession).where(AuthSession.account_id.in_(ids)))
        db.execute(delete(AuditEvent).where(AuditEvent.actor_id.in_(ids)))
        db.execute(delete(PrivateFile).where(PrivateFile.owner_id.in_(ids)))
        db.execute(delete(UserAccount).where(UserAccount.phone.in_(phones)))
        db.execute(delete(SmsChallenge).where(SmsChallenge.phone.in_(phones)))
        db.execute(delete(RequestDedup).where(RequestDedup.account_scope.in_(phones)))


@pytest.fixture
def catalog():
    state = {"types": [], "promotions": [], "vehicles": []}
    yield state
    with SessionLocal.begin() as db:
        if state["vehicles"]:
            db.execute(
                delete(QualificationSubmission).where(
                    QualificationSubmission.vehicle_id.in_(state["vehicles"])
                )
            )
            db.execute(delete(Vehicle).where(Vehicle.id.in_(state["vehicles"])))
        if state["types"]:
            db.execute(
                delete(PricingRuleVersion).where(PricingRuleVersion.vehicle_type_id.in_(state["types"]))
            )
            db.execute(
                delete(PromotionVersion).where(PromotionVersion.vehicle_type_id.in_(state["types"]))
            )
            db.execute(delete(VehicleType).where(VehicleType.id.in_(state["types"])))
        if state["promotions"]:
            db.execute(
                delete(PromotionQuota).where(PromotionQuota.promotion_id.in_(state["promotions"]))
            )
            db.execute(
                delete(PromotionVersion).where(PromotionVersion.promotion_id.in_(state["promotions"]))
            )
            db.execute(delete(Promotion).where(Promotion.id.in_(state["promotions"])))


def picture(fmt="PNG"):
    image = BytesIO()
    Image.new("RGB", (8, 8)).save(image, format=fmt)
    return image.getvalue()


def upload(actor, purpose):
    r = client.post(
        "files",
        headers=actor,
        data={"purpose": purpose},
        files={"file": ("image", picture(), "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    return r.json()["data"]["file_id"]


def demo_type_id():
    with SessionLocal() as db:
        return str(db.scalar(select(VehicleType.id).filter_by(code="DEMO")))


def test_vehicle_type_admin_create_update_and_audit(fresh, catalog):
    admin, _ = fresh("ADMIN")
    driver, _ = fresh("DRIVER")
    code = "T" + uuid4().hex[:6].upper()
    r = client.post("admin/vehicle-types", headers=admin, json={"code": code, "name": "测试专车"})
    assert r.status_code == 201, r.text
    created = r.json()["data"]
    catalog["types"].append(int(created["id"]))
    assert created == {
        "id": created["id"],
        "code": code,
        "name": "测试专车",
        "enabled": True,
    }
    duplicate = client.post("admin/vehicle-types", headers=admin, json={"code": code, "name": "重复"})
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "CODE_CONFLICT"
    assert (
        client.post(
            "admin/vehicle-types", headers=admin, json={"code": "bad code!", "name": "x"}
        ).status_code
        == 422
    )
    assert (
        client.post(
            "admin/vehicle-types", headers=driver, json={"code": code + "D", "name": "x"}
        ).status_code
        == 403
    )
    listed = client.get(
        "admin/vehicle-types", headers=admin, params={"enabled": "true", "page_size": 100}
    ).json()["data"]
    assert created["id"] in [item["id"] for item in listed["items"]]
    r = client.patch(
        f"admin/vehicle-types/{created['id']}",
        headers=admin,
        json={"name": "测试豪华车", "reason": "改名"},
    )
    assert r.status_code == 200, r.text
    changed = r.json()["data"]
    assert changed["vehicle_type"]["name"] == "测试豪华车" and changed["audit_id"]
    with SessionLocal() as db:
        audit = db.get(AuditEvent, int(changed["audit_id"]))
        assert audit.object_type == "VEHICLE_TYPE" and audit.reason == "改名"
        assert audit.change_json["before"]["name"] == "测试专车"
        assert audit.change_json["after"]["name"] == "测试豪华车"
    r = client.patch(
        f"admin/vehicle-types/{created['id']}",
        headers=admin,
        json={"enabled": False, "reason": "停用"},
    )
    assert r.status_code == 200 and r.json()["data"]["vehicle_type"]["enabled"] is False
    public = client.get("vehicle-types", headers=login("19900000001")).json()["data"]
    assert code not in [item["code"] for item in public]
    assert (
        client.patch(
            f"admin/vehicle-types/{created['id']}", headers=admin, json={"reason": "无变更"}
        ).status_code
        == 422
    )
    assert (
        client.patch(
            "admin/vehicle-types/987654321", headers=admin, json={"enabled": True, "reason": "x"}
        ).status_code
        == 404
    )


def test_pricing_trial_reuses_fare_service(fresh):
    admin, _ = fresh("ADMIN")
    rates = {
        "base_fare": "8.00",
        "base_distance_km": "3.000",
        "base_duration_min": "10.000",
        "price_per_km": "1.8000",
        "price_per_min": "0.3000",
    }
    r = client.post(
        "admin/pricing-versions/trial",
        headers=admin,
        json={**rates, "distance_m": 12000.0, "duration_s": 1680.0, "discount": "5.00"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["data"] == {
        "base": "8.00",
        "distance": "16.20",
        "duration": "5.40",
        "discount": "5.00",
        "rounding_adjustment": "0.00",
        "total": "24.60",
    }
    r = client.post(
        "admin/pricing-versions/trial",
        headers=admin,
        json={**rates, "distance_m": 13000.0, "duration_s": 1920.0, "discount": "5.00"},
    )
    assert r.json()["data"]["total"] == "27.60"
    r = client.post(
        "admin/pricing-versions/trial",
        headers=admin,
        json={**rates, "distance_m": 12000.0, "duration_s": 1680.0},
    )
    assert r.json()["data"]["discount"] == "0.00" and r.json()["data"]["total"] == "29.60"
    bad_scale = client.post(
        "admin/pricing-versions/trial",
        headers=admin,
        json={**rates, "price_per_km": "1.8", "distance_m": 12000.0, "duration_s": 1680.0},
    )
    assert bad_scale.status_code == 422
    negative = client.post(
        "admin/pricing-versions/trial",
        headers=admin,
        json={**rates, "base_fare": "-1.00", "distance_m": 12000.0, "duration_s": 1680.0},
    )
    assert negative.status_code == 422


def test_pricing_versions_publish_overlap_and_immutable_history(fresh, catalog):
    admin, _ = fresh("ADMIN")
    code = "P" + uuid4().hex[:6].upper()
    kind = client.post(
        "admin/vehicle-types", headers=admin, json={"code": code, "name": "计价测试车型"}
    ).json()["data"]
    catalog["types"].append(int(kind["id"]))
    type_id = kind["id"]
    rates = {
        "vehicle_type_id": type_id,
        "base_fare": "8.00",
        "base_distance_km": "3.000",
        "base_duration_min": "10.000",
        "price_per_km": "1.8000",
        "price_per_min": "0.3000",
    }
    r = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={
            **rates,
            "effective_at": "2027-01-01T00:00:00+08:00",
            "expires_at": "2027-02-01T00:00:00+08:00",
            "reason": "首版",
        },
    )
    assert r.status_code == 201, r.text
    first = r.json()["data"]
    assert first["version_no"] == 1 and first["base_fare"] == "8.00"
    assert first["base_distance_km"] == "3.000" and first["price_per_km"] == "1.8000"
    assert first["expires_at"] == "2027-01-31T16:00:00Z"
    overlap = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={
            **rates,
            "effective_at": "2027-01-15T00:00:00+08:00",
            "expires_at": "2027-02-15T00:00:00+08:00",
        },
    )
    assert overlap.status_code == 409 and overlap.json()["error"]["code"] == "PRICING_OVERLAP"
    assert overlap.json()["error"]["details"]["version_no"] == 1
    second = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={
            **rates,
            "base_fare": "10.00",
            "base_distance_km": "2.500",
            "effective_at": "2027-02-01T00:00:00+08:00",
            "expires_at": "2027-03-01T00:00:00+08:00",
        },
    )
    assert second.status_code == 201, second.text
    assert second.json()["data"]["version_no"] == 2
    third = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={**rates, "effective_at": "2027-03-01T00:00:00+08:00"},
    )
    assert third.status_code == 201 and third.json()["data"]["version_no"] == 3
    forever_overlap = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={**rates, "effective_at": "2028-01-01T00:00:00+08:00"},
    )
    assert forever_overlap.status_code == 409
    bad_window = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={
            **rates,
            "effective_at": "2027-01-01T00:00:00+08:00",
            "expires_at": "2027-01-01T00:00:00+08:00",
        },
    )
    assert bad_window.status_code == 422
    bad_scale = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={**rates, "price_per_km": "1.8", "effective_at": "2029-01-01T00:00:00+08:00"},
    )
    assert bad_scale.status_code == 422
    demo_overlap = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={**rates, "vehicle_type_id": demo_type_id(), "effective_at": "2027-01-01T00:00:00+08:00"},
    )
    assert demo_overlap.status_code == 409
    listed = client.get(
        "admin/pricing-versions", headers=admin, params={"vehicle_type_id": type_id}
    ).json()["data"]
    assert [v["version_no"] for v in listed["items"]] == [3, 2, 1] and listed["total"] == 3
    at_feb = client.get(
        "admin/pricing-versions",
        headers=admin,
        params={"vehicle_type_id": type_id, "at": "2027-02-15T00:00:00+08:00"},
    ).json()["data"]
    assert [v["version_no"] for v in at_feb["items"]] == [2]
    with SessionLocal() as db:
        january = rule_catalog.pricing_at(db, type_id, datetime(2027, 1, 15, 8, 0, tzinfo=BJ))
        february = rule_catalog.pricing_at(db, type_id, datetime(2027, 2, 15, 8, 0, tzinfo=BJ))
        june = rule_catalog.pricing_at(db, type_id, datetime(2027, 6, 1, 8, 0, tzinfo=BJ))
        history = rule_catalog.pricing_version(db, first["id"])
    assert january.version_no == 1 and Decimal(january.base_fare) == Decimal("8.00")
    assert february.version_no == 2 and Decimal(february.base_fare) == Decimal("10.00")
    assert june.version_no == 3
    assert history.version_no == 1 and Decimal(history.base_fare) == Decimal("8.00")
    assert (
        client.get("admin/pricing-versions", headers=admin, params={"at": "not-a-date"}).status_code
        == 422
    )
    disabled = client.patch(
        f"admin/vehicle-types/{type_id}", headers=admin, json={"enabled": False, "reason": "停用车型"}
    )
    assert disabled.status_code == 200
    blocked = client.post(
        "admin/pricing-versions",
        headers=admin,
        json={**rates, "effective_at": "2030-01-01T00:00:00+08:00"},
    )
    assert blocked.status_code == 422
    assert blocked.json()["error"]["code"] == "VEHICLE_TYPE_UNAVAILABLE"


def test_admin_vehicle_register_review_and_update(fresh, catalog):
    admin, _ = fresh("ADMIN")
    driver, _ = fresh("DRIVER")
    other, _ = fresh("DRIVER")
    driver_id = client.get("drivers/me", headers=driver).json()["data"]["driver_id"]
    type_id = demo_type_id()
    plate = "津C" + uuid4().hex[:5].upper()
    body = {
        "driver_id": driver_id,
        "vehicle_type_id": type_id,
        "plate_no": plate,
        "file_id": upload(driver, "VEHICLE"),
    }
    r = client.post("admin/vehicles", headers=admin, json=body)
    assert r.status_code == 201, r.text
    result = r.json()["data"]
    vehicle = result["vehicle"]
    catalog["vehicles"].append(int(vehicle["id"]))
    assert vehicle["approval_status"] == "PENDING" and vehicle["enabled"] is True
    assert vehicle["driver_id"] == driver_id and vehicle["plate_no"] == plate
    with SessionLocal() as db:
        expected_name = db.scalar(
            select(UserAccount.display_name)
            .join(DriverProfile, DriverProfile.account_id == UserAccount.id)
            .where(DriverProfile.id == int(driver_id))
        )
    assert vehicle["vehicle_type_code"] == "DEMO" and vehicle["driver_name"] == expected_name
    assert result["submission_id"]
    duplicate = client.post("admin/vehicles", headers=admin, json=body)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "PLATE_IN_USE"
    wrong_purpose = client.post(
        "admin/vehicles",
        headers=admin,
        json=body | {"plate_no": plate + "X", "file_id": upload(driver, "DRIVING")},
    )
    assert wrong_purpose.status_code == 422
    foreign = client.post(
        "admin/vehicles",
        headers=admin,
        json=body | {"plate_no": plate + "X", "file_id": upload(other, "VEHICLE")},
    )
    assert foreign.status_code == 422
    assert (
        client.post(
            "admin/vehicles",
            headers=admin,
            json=body | {"plate_no": plate + "X", "driver_id": "987654321"},
        ).status_code
        == 404
    )
    blocked = client.patch(
        f"admin/vehicles/{vehicle['id']}",
        headers=admin,
        json={"enabled": True, "reason": "绕过审核"},
    )
    assert blocked.status_code == 409 and blocked.json()["error"]["code"] == "VEHICLE_NOT_APPROVED"
    review = client.post(
        "admin/qualifications",
        headers=admin,
        json={"submission_id": result["submission_id"], "version_no": 1, "decision": "APPROVED"},
    )
    assert review.status_code == 200, review.text
    assert review.json()["data"]["vehicle_approval_status"] == "APPROVED"
    off = client.patch(
        f"admin/vehicles/{vehicle['id']}",
        headers=admin,
        json={"enabled": False, "reason": "停用检修"},
    )
    assert off.status_code == 200, off.text
    assert off.json()["data"]["vehicle"]["enabled"] is False
    with SessionLocal() as db:
        audit = db.get(AuditEvent, int(off.json()["data"]["audit_id"]))
        assert audit.object_type == "VEHICLE" and audit.reason == "停用检修"
        assert audit.change_json["before"]["enabled"] is True
    back = client.patch(
        f"admin/vehicles/{vehicle['id']}", headers=admin, json={"enabled": True, "reason": "恢复"}
    )
    assert back.status_code == 200 and back.json()["data"]["vehicle"]["enabled"] is True
    new_plate = plate + "N"
    changed = client.patch(
        f"admin/vehicles/{vehicle['id']}",
        headers=admin,
        json={"plate_no": new_plate, "reason": "换牌"},
    )
    assert changed.status_code == 200, changed.text
    assert changed.json()["data"]["vehicle"]["plate_no"] == new_plate
    assert changed.json()["data"]["vehicle"]["approval_status"] == "PENDING"
    assert (
        client.patch(
            f"admin/vehicles/{vehicle['id']}",
            headers=admin,
            json={"enabled": True, "reason": "未审启用"},
        ).status_code
        == 409
    )
    taken = client.patch(
        f"admin/vehicles/{vehicle['id']}",
        headers=admin,
        json={"plate_no": "津A·TEST1", "reason": "占用车牌"},
    )
    assert taken.status_code == 409 and taken.json()["error"]["code"] == "PLATE_IN_USE"
    with SessionLocal.begin() as db:
        db.execute(
            update(DriverProfile)
            .where(DriverProfile.id == int(driver_id))
            .values(online=True, active_vehicle_id=int(vehicle["id"]))
        )
    try:
        in_use = client.patch(
            f"admin/vehicles/{vehicle['id']}",
            headers=admin,
            json={"enabled": False, "reason": "使用中停用"},
        )
        assert in_use.status_code == 409 and in_use.json()["error"]["code"] == "VEHICLE_IN_USE"
        in_use_plate = client.patch(
            f"admin/vehicles/{vehicle['id']}",
            headers=admin,
            json={"plate_no": plate + "M", "reason": "使用中换牌"},
        )
        assert in_use_plate.status_code == 409
    finally:
        with SessionLocal.begin() as db:
            db.execute(
                update(DriverProfile)
                .where(DriverProfile.id == int(driver_id))
                .values(online=False, active_vehicle_id=None)
            )
    mine = client.get("admin/vehicles", headers=admin, params={"driver_id": driver_id}).json()["data"]
    assert [item["id"] for item in mine["items"]] == [vehicle["id"]]
    by_keyword = client.get("admin/vehicles", headers=admin, params={"keyword": new_plate}).json()[
        "data"
    ]
    assert vehicle["id"] in [item["id"] for item in by_keyword["items"]]
    assert client.get("admin/vehicles", headers=driver).status_code == 403
    profile = client.get("drivers/me", headers=driver).json()["data"]
    assert [(v["id"], v["plate_no"], v["approval_status"]) for v in profile["vehicles"]] == [
        (vehicle["id"], new_plate, "PENDING")
    ]


def test_promotion_publish_versions_quota_and_admin_list(fresh, catalog):
    admin, _ = fresh("ADMIN")
    code = "PRO" + uuid4().hex[:6].upper()
    window = {"valid_from": "2027-01-01T00:00:00+08:00", "valid_until": "2027-02-01T00:00:00+08:00"}
    base = {
        "code": code,
        "name": "新客立减",
        "total_quota": 10,
        "min_fare": "20.00",
        "discount_amount": "5.00",
        "per_user_limit": 1,
        **window,
    }
    r = client.post("admin/promotions", headers=admin, json=base)
    assert r.status_code == 201, r.text
    created = r.json()["data"]
    catalog["promotions"].append(int(created["id"]))
    assert created["enabled"] is True and created["remaining_quota"] == 10
    assert created["reserved_count"] == 0 and created["used_count"] == 0
    assert created["versions"][0]["version_no"] == 1
    assert created["versions"][0]["discount_amount"] == "5.00"
    duplicate = client.post("admin/promotions", headers=admin, json=base)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "CODE_CONFLICT"
    assert (
        client.post(
            "admin/promotions",
            headers=admin,
            json=base | {"code": code + "Z", "discount_amount": "0.00"},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "admin/promotions",
            headers=admin,
            json=base | {"code": code + "Z", "valid_until": window["valid_from"]},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "admin/promotions",
            headers=admin,
            json={k: v for k, v in base.items() if k != "total_quota"},
        ).status_code
        == 422
    )
    second = {
        "promotion_id": created["id"],
        "total_quota": 12,
        "discount_amount": "6.00",
        "valid_from": "2027-02-01T00:00:00+08:00",
        "valid_until": "2027-03-01T00:00:00+08:00",
    }
    r = client.post("admin/promotions", headers=admin, json=second)
    assert r.status_code == 201, r.text
    updated = r.json()["data"]
    assert [v["version_no"] for v in updated["versions"]] == [1, 2]
    assert updated["total_quota"] == 12 and updated["versions"][1]["discount_amount"] == "6.00"
    overlap = client.post(
        "admin/promotions",
        headers=admin,
        json=second
        | {"valid_from": "2027-01-15T00:00:00+08:00", "valid_until": "2027-02-10T00:00:00+08:00"},
    )
    assert overlap.status_code == 409 and overlap.json()["error"]["code"] == "PROMOTION_OVERLAP"
    assert overlap.json()["error"]["details"]["version_no"] == 1
    with SessionLocal.begin() as db:
        db.execute(
            update(Promotion)
            .where(Promotion.id == int(created["id"]))
            .values(reserved_count=5, used_count=3)
        )
    low = client.post(
        "admin/promotions",
        headers=admin,
        json=second
        | {
            "total_quota": 7,
            "valid_from": "2027-03-01T00:00:00+08:00",
            "valid_until": "2027-04-01T00:00:00+08:00",
        },
    )
    assert low.status_code == 409 and low.json()["error"]["code"] == "QUOTA_BELOW_USAGE"
    r = client.post(
        "admin/promotions",
        headers=admin,
        json=second
        | {
            "total_quota": 9,
            "enabled": False,
            "valid_from": "2027-03-01T00:00:00+08:00",
            "valid_until": "2027-04-01T00:00:00+08:00",
        },
    )
    assert r.status_code == 201, r.text
    final = r.json()["data"]
    assert final["enabled"] is False and final["remaining_quota"] == 1
    assert [v["version_no"] for v in final["versions"]] == [1, 2, 3]
    disabled_list = client.get(
        "admin/promotions", headers=admin, params={"enabled": "false", "page_size": 100}
    ).json()["data"]
    assert created["id"] in [item["id"] for item in disabled_list["items"]]
    enabled_list = client.get(
        "admin/promotions", headers=admin, params={"enabled": "true", "page_size": 100}
    ).json()["data"]
    assert created["id"] not in [item["id"] for item in enabled_list["items"]]
    assert client.get("admin/promotions", headers=login("19900000001")).status_code == 403
    assert (
        client.post(
            "admin/promotions",
            headers=admin,
            json=second
            | {
                "promotion_id": "987654321",
                "valid_from": "2027-04-02T00:00:00+08:00",
                "valid_until": "2027-05-01T00:00:00+08:00",
            },
        ).status_code
        == 404
    )


def test_passenger_available_promotions_filters(fresh, catalog):
    admin, _ = fresh("ADMIN")
    passenger, passenger_phone = fresh("PASSENGER")
    driver, _ = fresh("DRIVER")
    type_id = demo_type_id()
    code = "AV" + uuid4().hex[:6].upper()
    window = {"valid_from": "2027-01-01T00:00:00+08:00", "valid_until": "2027-03-01T00:00:00+08:00"}
    r = client.post(
        "admin/promotions",
        headers=admin,
        json={
            "code": code,
            "name": "全场满减",
            "total_quota": 5,
            "min_fare": "20.00",
            "discount_amount": "5.00",
            "per_user_limit": 1,
            **window,
        },
    )
    assert r.status_code == 201, r.text
    promo = r.json()["data"]
    catalog["promotions"].append(int(promo["id"]))
    version_id = promo["versions"][0]["id"]
    params = {
        "vehicle_type_id": type_id,
        "fare": "25.00",
        "departure_at": "2027-01-15T08:00:00+08:00",
    }
    r = client.get("promotions", headers=passenger, params=params)
    assert r.status_code == 200, r.text
    options = r.json()["data"]
    assert [o["promotion_version_id"] for o in options] == [version_id]
    option = options[0]
    assert option["discount_amount"] == "5.00" and option["min_fare"] == "20.00"
    assert option["remaining_uses"] == 1 and option["code"] == code and option["name"] == "全场满减"
    assert (
        client.get("promotions", headers=passenger, params=params | {"fare": "15.00"}).json()["data"]
        == []
    )
    assert (
        client.get(
            "promotions",
            headers=passenger,
            params=params | {"departure_at": "2027-04-01T08:00:00+08:00"},
        ).json()["data"]
        == []
    )
    assert (
        client.get(
            "promotions",
            headers=passenger,
            params=params | {"departure_at": "2026-12-31T08:00:00+08:00"},
        ).json()["data"]
        == []
    )
    assert (
        client.get(
            "promotions", headers=passenger, params=params | {"vehicle_type_id": "987654321"}
        ).status_code
        == 422
    )
    assert client.get("promotions", headers=passenger, params=params | {"fare": "25"}).status_code == 422
    assert client.get("promotions", headers=driver, params=params).status_code == 403
    assert client.get("promotions", headers=admin, params=params).status_code == 403
    assert client.get("promotions", params=params).status_code == 401
    with SessionLocal() as db:
        passenger_id = db.scalar(select(UserAccount.id).filter_by(phone=passenger_phone))
    with SessionLocal.begin() as db:
        db.add(
            PromotionQuota(
                promotion_id=int(promo["id"]),
                account_id=passenger_id,
                reserved_count=1,
                used_count=0,
            )
        )
    try:
        assert client.get("promotions", headers=passenger, params=params).json()["data"] == []
        with SessionLocal.begin() as db:
            db.execute(
                update(PromotionQuota)
                .where(
                    PromotionQuota.promotion_id == int(promo["id"]),
                    PromotionQuota.account_id == passenger_id,
                )
                .values(reserved_count=0, used_count=1)
            )
        assert client.get("promotions", headers=passenger, params=params).json()["data"] == []
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(PromotionQuota).where(PromotionQuota.promotion_id == int(promo["id"])))
    with SessionLocal.begin() as db:
        db.execute(
            update(Promotion)
            .where(Promotion.id == int(promo["id"]))
            .values(reserved_count=4, used_count=1)
        )
    assert client.get("promotions", headers=passenger, params=params).json()["data"] == []
    with SessionLocal.begin() as db:
        db.execute(
            update(Promotion)
            .where(Promotion.id == int(promo["id"]))
            .values(reserved_count=0, used_count=0)
        )
    other_code = "OT" + uuid4().hex[:6].upper()
    other_type = client.post(
        "admin/vehicle-types", headers=admin, json={"code": other_code, "name": "其他车型"}
    ).json()["data"]
    catalog["types"].append(int(other_type["id"]))
    limited_code = "LM" + uuid4().hex[:6].upper()
    r = client.post(
        "admin/promotions",
        headers=admin,
        json={
            "code": limited_code,
            "name": "快车专享",
            "total_quota": 3,
            "discount_amount": "2.00",
            "vehicle_type_id": type_id,
            **window,
        },
    )
    assert r.status_code == 201, r.text
    limited = r.json()["data"]
    catalog["promotions"].append(int(limited["id"]))
    demo_options = client.get("promotions", headers=passenger, params=params).json()["data"]
    assert [o["promotion_version_id"] for o in demo_options] == [
        version_id,
        limited["versions"][0]["id"],
    ]
    other_options = client.get(
        "promotions", headers=passenger, params=params | {"vehicle_type_id": other_type["id"]}
    ).json()["data"]
    assert [o["promotion_version_id"] for o in other_options] == [version_id]


def test_rule_catalog_promotion_version_snapshot(fresh, catalog):
    admin, _ = fresh("ADMIN")
    code = "SN" + uuid4().hex[:6].upper()
    r = client.post(
        "admin/promotions",
        headers=admin,
        json={
            "code": code,
            "name": "快照测试",
            "total_quota": 3,
            "min_fare": "10.00",
            "discount_amount": "4.50",
            "per_user_limit": 2,
            "vehicle_type_id": demo_type_id(),
            "valid_from": "2027-01-01T00:00:00+08:00",
            "valid_until": "2027-02-01T00:00:00+08:00",
        },
    )
    assert r.status_code == 201, r.text
    promo = r.json()["data"]
    catalog["promotions"].append(int(promo["id"]))
    version_id = promo["versions"][0]["id"]
    with SessionLocal() as db:
        snap = rule_catalog.promotion_version(db, version_id)
        assert snap.promotion_id == promo["id"] and snap.version_no == 1
        assert Decimal(snap.discount_amount) == Decimal("4.50")
        assert Decimal(snap.min_fare) == Decimal("10.00") and snap.per_user_limit == 2
        assert snap.vehicle_type_id == demo_type_id()
        assert snap.valid_from == datetime(2026, 12, 31, 16, 0, tzinfo=UTC)
        with pytest.raises(PromotionRuleUnavailable):
            rule_catalog.promotion_version(db, "bad")
        with pytest.raises(PromotionRuleUnavailable):
            rule_catalog.promotion_version(db, "987654321")
