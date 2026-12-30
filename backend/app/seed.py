"""Idempotent local fixtures. Never reset existing passwords or overwrite user data."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.admin.models import PricingRuleVersion, VehicleType
from app.modules.auth.models import UserAccount
from app.modules.auth.service import hasher
from app.modules.driver.models import DriverProfile, Vehicle
from app.modules.intelligent.network_import import DATA, import_network
from app.modules.passenger.models import EmergencyContact

DEMO_PASSWORD = "RideDemo!26"


def seed():
    if settings.app_env not in ("development", "test"):
        raise RuntimeError("仅允许在开发和测试环境写入样例")
    with SessionLocal.begin() as db:
        import_network(db, DATA, enable=True)
        kind = db.scalar(select(VehicleType).filter_by(code="DEMO"))
        # A seeded account can change both its nickname and its login number.
        existing_roles = set(db.scalars(select(UserAccount.role).distinct())) if kind else set()
        if not kind:
            kind = VehicleType(code="DEMO", name="模拟快车")
            db.add(kind)
            db.flush()
        if not db.scalar(select(PricingRuleVersion).filter_by(vehicle_type_id=kind.id, version_no=1)):
            db.add(
                PricingRuleVersion(
                    vehicle_type_id=kind.id,
                    version_no=1,
                    base_fare=Decimal("8.00"),
                    base_distance_km=Decimal("3.000"),
                    base_duration_min=Decimal("10.000"),
                    price_per_km=Decimal("1.8000"),
                    price_per_min=Decimal("0.3000"),
                    effective_at=datetime(2026, 1, 1),
                    expires_at=None,
                )
            )
        for i, (role, name) in enumerate(
            [("PASSENGER", "乘客小林"), ("DRIVER", "司机陈师傅"), ("ADMIN", "运营小周")], 1
        ):
            phone = f"1990000000{i}"
            if role in existing_roles or db.scalar(select(UserAccount.id).filter_by(phone=phone)):
                continue
            account = UserAccount(
                phone=phone,
                role=role,
                display_name=name,
                password_hash=hasher.hash(DEMO_PASSWORD),
                identity_status="APPROVED",
            )
            db.add(account)
            db.flush()
            if role == "DRIVER":
                driver = DriverProfile(account_id=account.id, qualification_status="APPROVED")
                db.add(driver)
                db.flush()
                db.add(
                    Vehicle(
                        driver_id=driver.id,
                        vehicle_type_id=kind.id,
                        plate_no="津A·TEST1",
                        approval_status="APPROVED",
                    )
                )
            if role == "PASSENGER":
                db.add(EmergencyContact(account_id=account.id, name="示例联系人", phone="19900000009"))


if __name__ == "__main__":
    seed()
    print("本地演示账号已就绪。")
