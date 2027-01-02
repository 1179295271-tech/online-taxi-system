"""D02 quote command owns its transaction; pure services never commit."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.amap.schemas import ReferenceDriving
from app.modules.admin.service import PricingRuleUnavailable, rule_catalog
from app.modules.intelligent.eta import EtaService
from app.modules.intelligent.models import RouteQuote
from app.modules.intelligent.routing import RouteService
from app.modules.intelligent.schemas import EtaDTO, EtaMethod, RouteDTO, RouteSource, SegmentType

from . import promotions
from .fare import FareService
from .schemas import QuoteDTO, QuoteRequest


def create_quote(
    db: Session,
    account_id: int,
    command: QuoteRequest,
    *,
    network_version: str | None = None,
    driving: ReferenceDriving | None = None,
    driver_pickup=None,
) -> QuoteDTO:
    if command.vehicle_type_id not in {v.id for v in rule_catalog.vehicle_types(db)}:
        raise BusinessError(422, "VEHICLE_TYPE_UNAVAILABLE", "所选车型当前不可用")
    try:
        pricing = rule_catalog.pricing_at(db, command.vehicle_type_id, command.departure_at)
    except PricingRuleUnavailable as exc:
        raise BusinessError(503, "PRICING_UNAVAILABLE", "出发时刻没有可用计价规则") from exc
    network, routing = RouteService.load(db, network_version)
    if network.region_json.get("synthetic") and settings.app_env == "production":
        raise BusinessError(503, "ROUTE_UNAVAILABLE", "生产环境不能使用教学模拟路网")
    if driving is None:
        origin = routing.match_node(network.version_tag, command.origin)
        destination = routing.match_node(network.version_tag, command.destination)
        route = routing.shortest_path(network.version_tag, origin.node_id, destination.node_id)
    else:
        # The caller adds endpoint nodes for dispatch; service geometry comes from AMap.
        origin, destination = command.origin, command.destination
        route = RouteDTO(
            source=RouteSource.AMAP,
            network_version=network.version_tag,
            from_node_id=origin.node_id,
            to_node_id=destination.node_id,
            edge_ids=[],
            polyline=driving.polyline,
            distance_m=driving.distance_m,
        )
    raw_basis = network.region_json.get("historical") if driving is None else None
    eta_service = EtaService.from_history(
        network.version_tag, raw_basis, production=settings.app_env == "production", db=db
    )
    basis = eta_service.basis
    if driving is None:
        eta = eta_service.predict(route, command.departure_at, SegmentType.SERVICE)
    else:
        eta = EtaDTO(
            segment_type=SegmentType.SERVICE,
            duration_s=driving.duration_s,
            estimated_arrival_at=command.departure_at + timedelta(seconds=driving.duration_s),
            method=EtaMethod.AMAP,
            model_version=None,
            updated_at=driving.updated_at,
        )
    shown_origin = command.origin.model_copy(update={"node_id": origin.node_id}) if driving else origin
    shown_destination = (
        command.destination.model_copy(update={"node_id": destination.node_id})
        if driving
        else destination
    )
    if eta.method == EtaMethod.UNAVAILABLE:
        raise BusinessError(503, "ETA_UNAVAILABLE", "缺少有效历史速度，暂不能生成费用报价")
    distance, duration = Decimal(str(route.distance_m)), Decimal(str(eta.duration_s))
    fare = FareService().calculate(pricing, distance, duration, Decimal(0))
    version = None
    if command.promotion_version_id is not None:
        version = promotions.version_for(db, command.promotion_version_id)
        activity, quota = promotions.balances(db, version, account_id, lock=False)
        gross = Decimal(fare.total)
        promotions.check_offer(
            version, activity, quota, command.vehicle_type_id, command.departure_at, gross
        )
        fare = FareService().calculate(
            pricing, distance, duration, min(gross, Decimal(version.discount_amount))
        )
    now = datetime.now(UTC)
    expires = now + timedelta(minutes=2)
    simulated = network.region_json.get("synthetic", False) or bool(basis and basis.synthetic)
    simulated = simulated or eta_service.model_synthetic
    snapshot = RouteQuote(
        account_id=account_id,
        network_id=network.id,
        route_kind=SegmentType.SERVICE.value,
        from_node_id=int(origin.node_id),
        to_node_id=int(destination.node_id),
        locations_json={
            "origin": shown_origin.model_dump(mode="json"),
            "destination": shown_destination.model_dump(mode="json"),
            "requested_origin": command.origin.model_dump(mode="json"),
            "requested_destination": command.destination.model_dump(mode="json"),
            "vehicle_type_id": command.vehicle_type_id,
            "route": route.model_dump(mode="json"),
            "eta": eta.model_dump(mode="json"),
            "historical_basis": raw_basis,
            "pricing": pricing.model_dump(mode="json"),
            "promotion": version.model_dump(mode="json") if version else None,
            "source_name": network.source_name,
            "license_note": network.license_note,
            "synthetic": simulated,
            **({"driver_pickup": driver_pickup.model_dump(mode="json")} if driver_pickup else {}),
        },
        edge_ids_json=route.edge_ids,
        distance_m=Decimal(str(route.distance_m)),
        departure_at=command.departure_at.astimezone(UTC).replace(tzinfo=None),
        duration_s=Decimal(str(eta.duration_s)),
        eta_method=eta.method.value,
        model_version=eta.model_version,
        pricing_rule_id=int(pricing.id),
        promotion_version_id=int(version.id) if version else None,
        fare_json=fare.model_dump(mode="json"),
        source=route.source.value,
        expires_at=expires.replace(tzinfo=None),
        created_at=now.replace(tzinfo=None),
    )
    db.add(snapshot)
    db.flush()
    result = QuoteDTO(
        quote_id=str(snapshot.id),
        expires_at=expires,
        origin=shown_origin,
        destination=shown_destination,
        vehicle_type_id=command.vehicle_type_id,
        departure_at=command.departure_at,
        pricing_rule_id=pricing.id,
        promotion_version_id=version.id if version else None,
        route=route,
        service_eta=eta,
        fare=fare,
        simulated=simulated,
        historical_basis_version=basis.version if basis else None,
    )
    db.commit()
    return result
