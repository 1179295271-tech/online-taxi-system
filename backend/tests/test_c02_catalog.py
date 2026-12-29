"""C02 catalog: idempotent seeds, versioned pricing lookup and the vehicle-types endpoint."""

from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.modules.admin.models import PricingRuleVersion, VehicleType
from app.modules.admin.service import PricingRuleUnavailable, rule_catalog
from app.seed import DEMO_PASSWORD, seed

client = TestClient(app)
api = "/api/v1"


def login(i):
    r = client.post(api + "/auth/login", json={"phone": f"1990000000{i}", "password": DEMO_PASSWORD})
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["data"]["access_token"]}


def demo_type(db):
    return db.scalar(sa.select(VehicleType).filter_by(code="DEMO"))


def test_seed_creates_single_immutable_pricing_version():
    with SessionLocal() as db:
        kind = demo_type(db)
        rules = db.scalars(sa.select(PricingRuleVersion).filter_by(vehicle_type_id=kind.id)).all()
        assert len(rules) == 1
        snap = rule_catalog.pricing_version(db, str(rules[0].id))
    assert snap.version_no == 1
    assert snap.vehicle_type_id == str(kind.id)
    assert Decimal(snap.base_fare) == Decimal("8.00")
    assert Decimal(snap.base_distance_km) == Decimal("3.000")
    assert Decimal(snap.base_duration_min) == Decimal("10.000")
    assert Decimal(snap.price_per_km) == Decimal("1.8000")
    assert Decimal(snap.price_per_min) == Decimal("0.3000")
    seed()
    seed()
    with SessionLocal() as db:
        assert (
            db.scalar(
                sa.select(sa.func.count(PricingRuleVersion.id)).filter_by(
                    vehicle_type_id=demo_type(db).id
                )
            )
            == 1
        )
        assert db.scalar(sa.select(sa.func.count(VehicleType.id)).filter_by(code="DEMO")) == 1


def test_pricing_at_picks_effective_version_and_reports_unavailable():
    with SessionLocal() as db:
        kind = demo_type(db)
        departure = datetime(2027, 1, 2, 8, 0, tzinfo=timezone(timedelta(hours=8)))
        snap = rule_catalog.pricing_at(db, str(kind.id), departure)
        assert snap.version_no == 1
        assert Decimal(snap.base_fare) == Decimal("8.00")
        assert rule_catalog.pricing_at(db, str(kind.id), datetime(2026, 1, 1)).version_no == 1
        with pytest.raises(PricingRuleUnavailable):
            rule_catalog.pricing_at(db, str(kind.id), datetime(2025, 12, 31, 23, 59))
        with pytest.raises(PricingRuleUnavailable):
            rule_catalog.pricing_at(db, "999999", departure)
        with pytest.raises(PricingRuleUnavailable):
            rule_catalog.pricing_at(db, "bad", departure)
        with pytest.raises(PricingRuleUnavailable):
            rule_catalog.pricing_version(db, "999999")
        with pytest.raises(PricingRuleUnavailable):
            rule_catalog.pricing_version(db, "bad")


def test_vehicle_types_visible_to_logged_in_passenger_and_driver():
    assert client.get(api + "/vehicle-types").status_code == 401
    for i in (1, 2):
        r = client.get(api + "/vehicle-types", headers=login(i))
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert [item["code"] for item in data] == ["DEMO"]
        assert data[0] == {
            "id": data[0]["id"],
            "code": "DEMO",
            "name": "模拟快车",
            "enabled": True,
        }
    assert client.get(api + "/vehicle-types", headers=login(3)).status_code == 403


def test_disabled_vehicle_type_is_hidden():
    with SessionLocal.begin() as db:
        hidden = VehicleType(code="HIDDEN", name="停用车型", enabled=False)
        db.add(hidden)
        db.flush()
        hidden_id = hidden.id
    try:
        r = client.get(api + "/vehicle-types", headers=login(1))
        assert "HIDDEN" not in [item["code"] for item in r.json()["data"]]
        with SessionLocal() as db:
            assert all(t.enabled for t in rule_catalog.vehicle_types(db))
    finally:
        with SessionLocal.begin() as db:
            db.execute(sa.delete(VehicleType).filter_by(id=hidden_id))
