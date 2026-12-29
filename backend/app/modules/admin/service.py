"""C02 RuleCatalogService: enabled vehicle types and versioned pricing snapshots."""

from datetime import UTC, datetime

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.modules.admin.models import PricingRuleVersion, VehicleType
from app.modules.admin.schemas import VehicleTypeDTO
from app.modules.order.ports import PricingSnapshot


class PricingRuleUnavailable(LookupError):
    """No pricing version exists for the requested vehicle type, rule id or departure time."""


def _as_utc_naive(moment: datetime) -> datetime:
    # MySQL DATETIME 与 SQLite 均存储无偏移量的 UTC。
    if moment.tzinfo is not None:
        return moment.astimezone(UTC).replace(tzinfo=None)
    return moment


def _to_pk(value: str) -> int | None:
    text = str(value)
    return int(text) if text.isdigit() and int(text) > 0 else None


def _snapshot(row: PricingRuleVersion) -> PricingSnapshot:
    return PricingSnapshot(
        id=str(row.id),
        vehicle_type_id=str(row.vehicle_type_id),
        version_no=row.version_no,
        base_fare=row.base_fare,
        base_distance_km=row.base_distance_km,
        base_duration_min=row.base_duration_min,
        price_per_km=row.price_per_km,
        price_per_min=row.price_per_min,
    )


class RuleCatalogService:
    """Read-only catalog consumed by D02 quotes and B03 page (admin.ports.RuleCatalogService)."""

    def vehicle_types(self, db: Session) -> list[VehicleTypeDTO]:
        rows = db.scalars(select(VehicleType).filter_by(enabled=True).order_by(VehicleType.id))
        return [
            VehicleTypeDTO(id=str(row.id), code=row.code, name=row.name, enabled=row.enabled)
            for row in rows
        ]

    def pricing_at(self, db: Session, vehicle_type_id: str, departure_at: datetime) -> PricingSnapshot:
        pk = _to_pk(vehicle_type_id)
        if pk is None:
            raise PricingRuleUnavailable(vehicle_type_id)
        moment = _as_utc_naive(departure_at)
        row = db.scalars(
            select(PricingRuleVersion)
            .filter(
                PricingRuleVersion.vehicle_type_id == pk,
                PricingRuleVersion.effective_at <= moment,
                or_(
                    PricingRuleVersion.expires_at.is_(None),
                    PricingRuleVersion.expires_at > moment,
                ),
            )
            .order_by(PricingRuleVersion.version_no.desc())
            .limit(1)
        ).first()
        if row is None:
            raise PricingRuleUnavailable(vehicle_type_id)
        return _snapshot(row)

    def pricing_version(self, db: Session, pricing_rule_id: str) -> PricingSnapshot:
        pk = _to_pk(pricing_rule_id)
        row = db.get(PricingRuleVersion, pk) if pk is not None else None
        if row is None:
            raise PricingRuleUnavailable(pricing_rule_id)
        return _snapshot(row)


rule_catalog = RuleCatalogService()
