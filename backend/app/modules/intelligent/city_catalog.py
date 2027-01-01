"""Idempotent development offerings. Amounts remain versioned in the pricing service."""

from datetime import datetime
from decimal import Decimal

from sqlalchemy import select

from app.modules.admin.models import PricingRuleVersion, Promotion, PromotionVersion, VehicleType


def ensure_catalog(db, default):
    kinds = [default]
    for code, name, base, km, minute in (
        ("CITY_COMFORT", "舒适专车", "15.00", "2.8000", "0.5000"),
        ("CITY_SIX", "六座商务", "22.00", "3.5000", "0.6000"),
    ):
        kind = db.scalar(select(VehicleType).where(VehicleType.code == code))
        if not kind:
            kind = VehicleType(code=code, name=name, enabled=True)
            db.add(kind)
            db.flush()
            db.add(
                PricingRuleVersion(
                    vehicle_type_id=kind.id,
                    version_no=1,
                    base_fare=Decimal(base),
                    base_distance_km=Decimal("3.000"),
                    base_duration_min=Decimal("10.000"),
                    price_per_km=Decimal(km),
                    price_per_min=Decimal(minute),
                    effective_at=datetime(2026, 1, 1),
                )
            )
        if kind.enabled:
            kinds.append(kind)
    promotion = db.scalar(select(Promotion).where(Promotion.code == "CITY_DEMO_3"))
    if not promotion:
        promotion = Promotion(
            code="CITY_DEMO_3",
            name="城市出行立减券（演示）",
            total_quota=100000,
            reserved_count=0,
            used_count=0,
            enabled=True,
        )
        db.add(promotion)
        db.flush()
        db.add(
            PromotionVersion(
                promotion_id=promotion.id,
                version_no=1,
                min_fare=Decimal("0.00"),
                discount_amount=Decimal("3.00"),
                per_user_limit=20,
                vehicle_type_id=None,
                valid_from=datetime(2026, 1, 1),
                valid_until=datetime(2036, 1, 1),
            )
        )
    db.flush()
    return kinds
