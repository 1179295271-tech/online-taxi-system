"""Development-only, authenticated city fleet controls."""

from typing import Annotated

from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import select

from app.common.contracts import IdempotencyKey
from app.core.config import settings
from app.core.dependencies import DB, Role, User, require
from app.core.http import BusinessError, Result, ok
from app.integrations.amap import service as amap
from app.modules.order.models import RideOrder
from app.modules.order.schemas import CreateOrderRequest, OrderDTO, QuoteDTO, QuoteRequest

from . import city
from .city_schemas import (
    CityAutomatic,
    CityCenter,
    CityCreate,
    CityJoin,
    CityMode,
    CityRespond,
    CityState,
    JourneyDTO,
    JourneyStep,
    MapCapabilities,
)
from .models import CityScenario, RouteQuote

router = APIRouter(tags=["城市调度模拟"], dependencies=[Depends(require(Role.PASSENGER, Role.DRIVER))])
Key = Annotated[IdempotencyKey, Header(alias="Idempotency-Key")]


@router.get("/city/capabilities", response_model=Result[MapCapabilities])
def capabilities(request: Request):
    configured = bool(
        settings.amap_web_service_key and settings.amap_web_service_key.get_secret_value().strip()
    )
    return ok(
        request,
        MapCapabilities(
            amap_configured=configured,
            city_simulation=True,
            message="高德服务已配置"
            if configured
            else "高德服务未配置；可使用城市预设及模拟地图。配置后可加载高德底图、搜索地址和定位。",
        ),
    )


@router.get("/city/resolve", response_model=Result[CityCenter])
def resolve_city(request: Request, name: str = Query(min_length=1, max_length=40)):
    data = amap._request("/v3/config/district", keywords=name, subdistrict="0")
    try:
        item = data["districts"][0]
        point = amap._point(item["center"])
        return ok(request, CityCenter(**point.model_dump(), name=item["name"], adcode=item["adcode"]))
    except (KeyError, TypeError, IndexError, ValueError):
        raise BusinessError(422, "INVALID_ARGUMENT", "未找到该城市，请输入完整城市名称") from None


@router.get("/city/current", response_model=Result[CityState | None])
def current(request: Request, db: DB, user: User):
    rows = db.scalars(select(CityScenario).order_by(CityScenario.created_at.desc()))
    row = next(
        (
            s
            for s in rows
            if s.owner_id == user.account.id
            or any(d["account_id"] == user.account.id for d in s.fleet_json)
        ),
        None,
    )
    return ok(request, city.state(db, row, user) if row else None)


@router.post("/city/scenarios", response_model=Result[CityState], status_code=201)
def create(request: Request, db: DB, user: User, body: CityCreate):
    return ok(request, city.create(db, user, body))


@router.post("/city/join", response_model=Result[CityState])
def join(request: Request, db: DB, user: User, body: CityJoin):
    row = db.get(CityScenario, body.scenario_id)
    if row is None:
        raise city.denied()
    return ok(request, city.join(db, row, user))


@router.post(
    "/city/leave", response_model=Result[dict[str, bool]], summary="司机退出模拟场景并清除模拟定位、收车"
)
def leave(request: Request, db: DB, user: User):
    return ok(request, city.leave(db, user))


@router.post("/city/scenarios/{id}/mode", response_model=Result[CityState])
def mode(request: Request, db: DB, user: User, id: str, body: CityMode):
    row = city.scene(db, id, user, owner=True)
    db.refresh(row, with_for_update=True)
    active = db.scalar(
        select(RideOrder.id)
        .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
        .where(
            RouteQuote.network_id == row.network_id, RideOrder.status.not_in(("CANCELLED", "COMPLETED"))
        )
    )
    if active:
        raise BusinessError(409, "STATE_CONFLICT", "请先完成或取消当前订单，再切换接单方式")
    row.config_json = dict(row.config_json, mode=body.mode)
    city.note(row, "接单方式已切换", "平台智能派单" if body.mode == "PLATFORM" else "司机抢单大厅")
    db.commit()
    return ok(request, city.state(db, row, user))


@router.post("/city/scenarios/{id}/quotes", response_model=Result[QuoteDTO], status_code=201)
def quote(request: Request, db: DB, user: User, id: str, body: QuoteRequest, preset_route: bool = False):
    return ok(
        request,
        city.quote(db, city.scene(db, id, user, owner=True), user, body, preset_route=preset_route),
    )


@router.post(
    "/city/scenarios/{id}/automatic", response_model=Result[CityState], summary="切换模拟司机自动应答"
)
def automatic(request: Request, db: DB, user: User, id: str, body: CityAutomatic):
    from app.modules.admin.models import VehicleType
    from app.modules.driver.models import DriverProfile, Vehicle

    from .city_catalog import ensure_catalog

    row = city.scene(db, id, user, owner=True)
    db.refresh(row, with_for_update=True)
    config = dict(row.config_json, automatic=body.automatic)
    kinds = ensure_catalog(db, db.get(VehicleType, int(config["vehicle_type_id"])))
    config["vehicle_type_ids"] = [str(k.id) for k in kinds]
    row.config_json = config
    for i, entry in enumerate(row.fleet_json):
        driver = db.get(DriverProfile, entry["driver_id"])
        if entry["simulated"] and not driver.busy_order_id and not driver.pending_offer_id:
            vehicle = db.get(Vehicle, driver.active_vehicle_id) if driver.active_vehicle_id else None
            if vehicle:
                vehicle.vehicle_type_id = kinds[(i // 2) % len(kinds)].id
    db.commit()
    return ok(request, city.state(db, row, user))


@router.post(
    "/city/scenarios/{id}/preference", response_model=Result[CityState], summary="司机切换本人接单偏好"
)
def preference(request: Request, db: DB, user: User, id: str, body: CityMode):
    from app.modules.driver.models import DriverProfile

    row = city.scene(db, id, user)
    if row.config_json.get("paired_driver_account") and body.mode != "HALL":
        raise BusinessError(409, "STATE_CONFLICT", "体验车队订单请在抢单大厅接取")
    if user.account.role != "DRIVER":
        raise BusinessError(403, "FORBIDDEN", "接单偏好仅由司机本人设置")
    driver = db.scalar(
        select(DriverProfile).where(DriverProfile.account_id == user.account.id).with_for_update()
    )
    if not driver or driver.busy_order_id or driver.pending_offer_id:
        raise BusinessError(409, "STATE_CONFLICT", "请先完成当前任务或应答指派")
    db.refresh(row, with_for_update=True)
    row.fleet_json = [
        dict(d, preference=body.mode) if d["account_id"] == user.account.id else d
        for d in row.fleet_json
    ]
    city.note(
        row,
        "司机接单偏好更新",
        user.account.display_name + (" · 平台派单" if body.mode == "PLATFORM" else " · 自主抢单"),
    )
    db.commit()
    return ok(request, city.state(db, row, user))


@router.post("/city/scenarios/{id}/orders", response_model=Result[OrderDTO], status_code=201)
def book(request: Request, db: DB, user: User, id: str, body: CreateOrderRequest, key: Key):
    return ok(request, city.book(db, city.scene(db, id, user, owner=True), user, body, key))


@router.post("/city/scenarios/{id}/tick", response_model=Result[CityState])
def tick(request: Request, db: DB, user: User, id: str):
    return ok(request, city.tick(db, city.scene(db, id, user), user))


@router.post("/city/scenarios/{id}/respond", response_model=Result[CityState])
def respond(request: Request, db: DB, user: User, id: str, body: CityRespond, key: Key):
    return ok(request, city.respond(db, city.scene(db, id, user), user, body, key))


@router.get("/city/driver-orders/{order_id}/journey", response_model=Result[JourneyDTO])
def driver_order_journey(request: Request, db: DB, user: User, order_id: str):
    from app.modules.order import demo_journey

    return ok(request, demo_journey.read(db, user, None, order_id))


@router.post("/city/driver-orders/journey-step", response_model=Result[JourneyDTO])
def driver_order_step(request: Request, db: DB, user: User, body: JourneyStep, key: Key):
    from app.modules.order import demo_journey

    return ok(request, demo_journey.command(db, user, None, body, key))


@router.get(
    "/city/scenarios/{id}/journeys/{order_id}",
    response_model=Result[JourneyDTO],
    summary="场景所有者读取模拟行程分步进度",
)
def journey(request: Request, db: DB, user: User, id: str, order_id: str):
    from app.modules.order import demo_journey

    return ok(request, demo_journey.read(db, user, id, order_id))


@router.post(
    "/city/scenarios/{id}/journey-step",
    response_model=Result[JourneyDTO],
    summary="场景所有者逐步推进模拟司机履约",
)
def journey_step(request: Request, db: DB, user: User, id: str, body: JourneyStep, key: Key):
    from app.modules.order import demo_journey

    return ok(request, demo_journey.command(db, user, id, body, key))
