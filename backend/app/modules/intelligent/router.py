from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ValidationError

from app.core.dependencies import DB, Role, require
from app.core.http import BusinessError, Result, ok
from app.modules.admin.service import PricingRuleUnavailable, rule_catalog
from app.modules.order.fare import FareService

from .eta import EtaService, HistoricalBasis
from .routing import RouteService
from .schemas import EtaMethod, SegmentType

router = APIRouter(tags=["智能服务"], dependencies=[Depends(require(Role.PASSENGER))])


class Place(StrEnum):
    GATE = "北门"
    LIBRARY = "图书馆"
    GYM = "体育馆"


class Preview(BaseModel):
    distance_m: float
    duration_s: float
    estimated_fare: str
    simulated: bool = True
    source: str
    method: str
    network_version: str


@router.get(
    "/demo/route", response_model=Result[Preview], summary="模拟路线预览（仅开发，不生成可下单报价）"
)
def preview(request: Request, db: DB, origin: Place, destination: Place):
    if origin == destination:
        raise BusinessError(422, "INVALID_ARGUMENT", "请选择不同的起点和终点")
    network, routing = RouteService.load(db, "campus-demo-v1")
    by_name = {n.name: n for n in routing.nodes.values()}
    start, end = by_name[origin.value], by_name[destination.value]
    route = routing.shortest_path(network.version_tag, start.id, end.id)
    now = datetime.now(UTC)
    try:
        basis = HistoricalBasis.model_validate(network.region_json.get("historical"))
    except ValidationError:
        basis = None
    eta = EtaService.from_db(db, network.version_tag, basis).predict(route, now, SegmentType.SERVICE)
    if eta.method == EtaMethod.UNAVAILABLE:
        raise BusinessError(503, "ETA_UNAVAILABLE", "开发路网的历史速度依据不可用")
    kinds = rule_catalog.vehicle_types(db)
    if not kinds:
        raise BusinessError(503, "PRICING_UNAVAILABLE", "暂无可用车型和计价规则")
    try:
        rule = rule_catalog.pricing_at(db, kinds[0].id, now)
    except PricingRuleUnavailable as exc:
        raise BusinessError(503, "PRICING_UNAVAILABLE", "暂无可用计价规则") from exc
    fare = FareService().calculate(
        rule, Decimal(str(route.distance_m)), Decimal(str(eta.duration_s)), Decimal(0)
    )
    return ok(
        request,
        Preview(
            distance_m=route.distance_m,
            duration_s=eta.duration_s,
            estimated_fare=fare.total,
            source=route.source.value,
            method=eta.method.value,
            network_version=network.version_tag,
        ),
    )
