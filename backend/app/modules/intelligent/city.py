"""Explicit, owner-scoped development fleet using the real order/dispatch commands.

Scene metadata is locked before changing its fleet. Business commands retain their
own account -> driver -> vehicle -> order locking, CAS and idempotency boundary.
No real passenger/driver credentials are accepted for impersonation.
"""

import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from math import cos, radians
from random import Random
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import MapPoint
from app.modules.admin.models import VehicleType
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.auth.service import Principal, utcnow
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.driver.schemas import OnlineRequest
from app.modules.driver.service import set_online, update_shift
from app.modules.order import schedule, service
from app.modules.order.dispatch import DispatchService
from app.modules.order.models import DispatchOffer, RequestDedup, RideOrder
from app.modules.order.quote import create_quote
from app.modules.order.read import order_dto
from app.modules.order.schemas import (
    AcceptOrderRequest,
    CreateOrderRequest,
    QuoteRequest,
    RejectOfferRequest,
)

from .city_catalog import ensure_catalog
from .city_schemas import CityCreate, CityDriver, CityRespond, CityState
from .models import CityScenario, RoadEdge, RoadNetwork, RoadNode, RouteQuote
from .routing import ground_distance
from .schemas import PlaceDTO, PointDTO


def denied():
    return BusinessError(404, "RESOURCE_NOT_FOUND", "场景不存在或你尚未加入该场景")


def scene(db: Session, identity: str, user: Principal, *, owner: bool = False) -> CityScenario:
    row = db.get(CityScenario, identity)
    if row is None:
        raise denied()
    joined = any(d["account_id"] == user.account.id for d in row.fleet_json)
    if row.owner_id != user.account.id and (owner or not joined):
        raise denied()
    return row


def note(row, title, detail):
    row.trace_json = [
        *row.trace_json[-29:],
        {"at": datetime.now(UTC).isoformat(), "title": title, "detail": detail},
    ]


def point(node):
    return PointDTO(longitude=float(node.longitude), latitude=float(node.latitude), coord_system="GCJ02")


def edge(db, network, a, b):
    distance = max(1, round(ground_distance(point(a), point(b)) * 1.2, 3))
    for start, end in ((a, b), (b, a)):
        db.add(
            RoadEdge(
                network_id=network.id,
                from_node_id=start.id,
                to_node_id=end.id,
                length_m=Decimal(str(distance)),
                speed_limit_kmh=40,
                signal_count=1,
                enabled=True,
                geometry_json=[point(start).model_dump(mode="json"), point(end).model_dump(mode="json")],
            )
        )


def create(db: Session, user: Principal, body: CityCreate):
    if user.account.role != "PASSENGER":
        raise BusinessError(403, "FORBIDDEN", "请由乘客创建场景")
    if (
        body.center.coord_system != "GCJ02"
        or not 73 < body.center.longitude < 136
        or not 18 < body.center.latitude < 54
    ):
        raise BusinessError(422, "INVALID_COORDINATE", "请选择中国境内城市的 GCJ02 坐标")
    # Replacing an active scene would strand a live order and hide its dispatch controls.
    active = db.scalar(
        select(RideOrder.id).where(
            RideOrder.passenger_id == user.account.id,
            RideOrder.status.not_in(("CANCELLED", "COMPLETED")),
        )
    )
    if active:
        raise BusinessError(409, "ACTIVE_ORDER_EXISTS", "请先完成或取消当前行程，再创建或切换场景")
    kind = db.scalar(select(VehicleType).where(VehicleType.enabled.is_(True)).order_by(VehicleType.id))
    if kind is None:
        raise BusinessError(503, "VEHICLE_TYPE_UNAVAILABLE", "请先配置车型和计价规则")
    kinds = ensure_catalog(db, kind)
    identity = uuid4().hex
    lng, lat = body.center.longitude, body.center.latitude
    now = datetime.now(UTC)
    network = RoadNetwork(
        version_tag="city-" + identity,
        source_name="城市调度模拟器 · 合成网格道路",
        license_note="教学合成道路，非高德实际路网；底图仅用于参考",
        coord_system="GCJ02",
        enabled=True,
        region_json={
            "bounds": [lng - 0.4, lat - 0.3, lng + 0.4, lat + 0.3],
            "synthetic": True,
            "historical": {
                "version": "city-speed-v1",
                "source": "模拟均速 30 km/h",
                "synthetic": True,
                "sample_count": 100,
                "observed_until": now.isoformat(),
                "valid_until": (now + timedelta(days=30)).isoformat(),
                "distance_m": "30000",
                "duration_s": "3600",
            },
        },
    )
    db.add(network)
    db.flush()
    nodes = []
    names = [
        "西北接驾点",
        "北侧接驾点",
        "东北接驾点",
        "西侧接驾点",
        "城市中心",
        "东侧接驾点",
        "西南接驾点",
        "南侧接驾点",
        "东南接驾点",
    ]
    for i in range(9):
        node = RoadNode(
            network_id=network.id,
            node_code=f"S{i}",
            name=names[i],
            longitude=round(lng + (i % 3 - 1) * 0.012 / cos(radians(lat)), 7),
            latitude=round(lat + (1 - i // 3) * 0.012, 7),
            pickup_allowed=True,
        )
        db.add(node)
        nodes.append(node)
    db.flush()
    for i, node in enumerate(nodes):
        if i % 3 < 2:
            edge(db, network, node, nodes[i + 1])
        if i < 6:
            edge(db, network, node, nodes[i + 3])
    fleet = []
    rng = Random(body.seed)
    for i in range(body.drivers):
        account = UserAccount(
            phone="SIM-" + uuid4().hex[:16],
            password_hash="!simulation-no-login",
            role="DRIVER",
            display_name=["陈", "李", "王", "张", "刘", "赵", "周", "吴"][i % 8] + f"师傅 {i + 1:02}",
            identity_status="APPROVED",
            status="ACTIVE",
        )
        db.add(account)
        db.flush()
        driver = DriverProfile(
            account_id=account.id,
            rating=Decimal(str(round(rng.uniform(4.1, 5), 2))),
            qualification_status="APPROVED",
            online=True,
        )
        db.add(driver)
        db.flush()
        vehicle = Vehicle(
            driver_id=driver.id,
            vehicle_type_id=kinds[(i // 2) % len(kinds)].id,
            plate_no="模拟" + uuid4().hex[:10],
            approval_status="APPROVED",
            enabled=True,
        )
        db.add(vehicle)
        db.flush()
        driver.active_vehicle_id = vehicle.id
        node = nodes[rng.randrange(9)]
        db.add(
            DriverLocation(
                driver_id=driver.id,
                **point(node).model_dump(mode="json"),
                collected_at=utcnow(),
                received_at=utcnow(),
                source="SIMULATED",
            )
        )
        fleet.append(
            {"driver_id": driver.id, "account_id": account.id, "simulated": True, "node": i % 9}
        )
    row = CityScenario(
        id=identity,
        owner_id=user.account.id,
        network_id=network.id,
        config_json={
            "city": body.city.strip(),
            "center": body.center.model_dump(mode="json"),
            "mode": body.mode,
            "vehicle_type_id": str(kind.id),
            "vehicle_type_ids": [str(k.id) for k in kinds],
            "last_tick": now.timestamp(),
            "tick": 0,
            "automatic": body.automatic,
        },
        fleet_json=fleet,
        trace_json=[],
        created_at=utcnow(),
    )
    note(row, "车队已就绪", f"{body.city} · {body.drivers} 名模拟司机 · 所有订单使用真实状态机")
    db.add(row)
    db.commit()
    return state(db, row, user)


def state(db, row, user):
    network = db.get(RoadNetwork, row.network_id)
    nodes = list(
        db.scalars(select(RoadNode).where(RoadNode.network_id == row.network_id).order_by(RoadNode.id))
    )
    orders = list(
        db.scalars(
            select(RideOrder)
            .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
            .where(RouteQuote.network_id == row.network_id)
            .order_by(RideOrder.id.desc())
            .limit(20)
        )
    )
    fleet = []
    for entry in row.fleet_json:
        driver = db.get(DriverProfile, entry["driver_id"], populate_existing=True)
        account = db.get(UserAccount, driver.account_id)
        vehicle = db.get(Vehicle, driver.active_vehicle_id) if driver.active_vehicle_id else None
        if vehicle is None:
            vehicle = db.scalar(
                select(Vehicle).where(Vehicle.driver_id == driver.id).order_by(Vehicle.id)
            )
        loc = db.get(DriverLocation, driver.id, populate_existing=True)
        offer = db.get(DispatchOffer, driver.pending_offer_id) if driver.pending_offer_id else None
        audit = (offer.cost_json or {}) if offer else {}
        fleet.append(
            CityDriver(
                id=str(driver.id),
                name=account.display_name,
                plate=vehicle.plate_no if vehicle else "暂无当班车辆",
                rating=float(driver.rating),
                position=PointDTO(
                    longitude=float(loc.longitude), latitude=float(loc.latitude), coord_system="GCJ02"
                ),
                state="OFFLINE"
                if not driver.online
                else "BUSY"
                if driver.busy_order_id
                else "OFFERED"
                if offer
                else "IDLE",
                simulated=entry["simulated"],
                controllable=(entry["simulated"] and row.owner_id == user.account.id)
                or driver.account_id == user.account.id,
                order_id=str(driver.busy_order_id or offer.order_id)
                if driver.busy_order_id or offer
                else None,
                pickup_m=audit.get("pickup_m"),
                pickup_s=audit.get("pickup_s"),
                cost=audit.get("cost"),
                preference=entry.get("preference", row.config_json["mode"]),
                vehicle_type_id=str(vehicle.vehicle_type_id) if vehicle else None,
            )
        )
    return CityState(
        paired_experience=bool(row.config_json.get("paired_driver_account")),
        id=row.id,
        city=row.config_json["city"],
        center=row.config_json["center"],
        mode=row.config_json["mode"],
        network_version=network.version_tag,
        vehicle_type_id=row.config_json["vehicle_type_id"],
        vehicle_type_ids=row.config_json.get("vehicle_type_ids", [row.config_json["vehicle_type_id"]]),
        stops=[PlaceDTO(name=n.name, node_id=str(n.id), **point(n).model_dump()) for n in nodes],
        drivers=fleet,
        orders=[order_dto(db, o) for o in orders],
        trace=row.trace_json,
        automatic=row.config_json.get("automatic", False),
    )


def quote(db, row, user, body: QuoteRequest, *, preset_route: bool = False):
    if body.vehicle_type_id not in row.config_json.get(
        "vehicle_type_ids", [row.config_json["vehicle_type_id"]]
    ):
        raise BusinessError(422, "VEHICLE_TYPE_UNAVAILABLE", "该场景使用创建时选择的车型")
    # External requests finish before taking the scene lock. No silent synthetic fallback.
    configured = bool(
        settings.amap_web_service_key and settings.amap_web_service_key.get_secret_value().strip()
    )
    for place in (body.origin, body.destination):
        if (
            place.coord_system != "GCJ02"
            or not 73 < place.longitude < 136
            or not 18 < place.latitude < 54
        ):
            raise BusinessError(422, "INVALID_COORDINATE", "请选择中国境内有效地址")
    w, s, e, n = db.get(RoadNetwork, row.network_id).region_json["bounds"]
    if not w < body.origin.longitude < e or not s < body.origin.latitude < n:
        raise BusinessError(422, "INVALID_COORDINATE", "上车点不在当前车队服务城市，请先切换出发城市")
    driving = (
        amap.driving(
            MapPoint(**body.origin.model_dump(exclude={"name", "node_id"})),
            MapPoint(**body.destination.model_dump(exclude={"name", "node_id"})),
        )
        if configured and not preset_route
        else None
    )
    # Add addresses to the dispatch graph. AMAP service geometry is frozen separately.
    db.refresh(row, with_for_update=True)
    network = db.get(RoadNetwork, row.network_id)
    nodes = list(db.scalars(select(RoadNode).where(RoadNode.network_id == row.network_id)))
    for field in ("origin", "destination"):
        place = getattr(body, field)
        w, s, e, n = network.region_json["bounds"]
        if driving is None and not (w < place.longitude < e and s < place.latitude < n):
            raise BusinessError(422, "INVALID_COORDINATE", "选点超出城市模拟范围，请切换城市或调整选点")
        nearest = min(nodes, key=lambda p: ground_distance(place, point(p)))
        if ground_distance(place, point(nearest)) < 1:
            body = body.model_copy(update={field: place.model_copy(update={"node_id": str(nearest.id)})})
            continue
        if len(nodes) >= 100:
            raise BusinessError(409, "STATE_CONFLICT", "本场景选点已达上限，请结束行程后新建场景")
        node = RoadNode(
            network_id=network.id,
            node_code=uuid4().hex,
            name=place.name,
            longitude=Decimal(str(place.longitude)),
            latitude=Decimal(str(place.latitude)),
            pickup_allowed=True,
        )
        db.add(node)
        db.flush()
        body = body.model_copy(update={field: place.model_copy(update={"node_id": str(node.id)})})
        for other in sorted(nodes, key=lambda p: ground_distance(place, point(p)))[:3]:
            edge(db, network, node, other)
        nodes.append(node)
    db.flush()
    return create_quote(db, user.account.id, body, network_version=network.version_tag, driving=driving)


def book(db, row, user, body: CreateOrderRequest, key):
    quoted = db.get(RouteQuote, int(body.quote_id))
    if quoted is None or quoted.network_id != row.network_id or quoted.account_id != user.account.id:
        raise denied()
    return service.create(db, user, body, key)


def tick(db, row, user):
    db.refresh(row, with_for_update=True)
    now = utcnow()
    config = dict(row.config_json)
    if datetime.now(UTC).timestamp() - config["last_tick"] >= 3:
        config["tick"] += 1
        config["last_tick"] = datetime.now(UTC).timestamp()
        row.config_json = config
        nodes = list(
            db.scalars(
                select(RoadNode)
                .where(RoadNode.network_id == row.network_id)
                .order_by(RoadNode.id)
                .limit(9)
            )
        )
        # Idle simulated cars move one grid edge, at most once per 30s; busy cars stay bound.
        for i, entry in enumerate(row.fleet_json):
            if not entry["simulated"]:
                joined = db.get(DriverProfile, entry["driver_id"])
                loc = db.get(DriverLocation, entry["driver_id"])
                if joined.online and not joined.busy_order_id and loc and loc.source == "SIMULATED":
                    loc.collected_at = loc.received_at = now
                continue
            driver = db.get(DriverProfile, entry["driver_id"])
            if not driver.online:
                continue
            if driver.busy_order_id:
                # Active journeys are exclusively sampled by the journey simulator.
                continue
            loc = db.get(DriverLocation, driver.id)
            if config["tick"] % 10 == 0 and not driver.busy_order_id and not driver.pending_offer_id:
                node = min(
                    nodes,
                    key=lambda n: ground_distance(
                        point(n),
                        PointDTO(
                            longitude=float(loc.longitude),
                            latitude=float(loc.latitude),
                            coord_system="GCJ02",
                        ),
                    ),
                )
                index = nodes.index(node)
                choices = [
                    j
                    for j in (index - 3, index + 3, index - 1, index + 1)
                    if 0 <= j < 9 and abs(j // 3 - index // 3) + abs(j % 3 - index % 3) == 1
                ]
                node = nodes[choices[(config["tick"] + i) % len(choices)]]
                loc.longitude, loc.latitude = node.longitude, node.latitude
            loc.collected_at = loc.received_at = now
        db.commit()
    else:
        db.commit()
    ids = list(
        db.scalars(
            select(RideOrder.id)
            .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
            .where(
                RouteQuote.network_id == row.network_id, RideOrder.status.in_(("DISPATCHING", "OFFERED"))
            )
        )
    )
    db.commit()
    for identity in ids:
        schedule.timed_transition(db, identity, now)
    platform_ids = {
        d["driver_id"]
        for d in row.fleet_json
        if d.get("preference", row.config_json["mode"]) == "PLATFORM"
    }
    if platform_ids:
        plan = DispatchService.propose(
            db,
            now,
            network_version=db.get(RoadNetwork, row.network_id).version_tag,
            driver_ids=platform_ids,
        )
        db.commit()
        results = DispatchService.commit(db, plan, utcnow)
        if results:
            db.refresh(row, with_for_update=True)
            for suggestion in plan.suggestions:
                p = suggestion.pair
                note(
                    row,
                    "智能指派已发出",
                    f"订单 {p.order_id} → 司机 {p.driver_id} · 接驾 {p.pickup_route.distance_m:.0f}m / {p.pickup_eta.duration_s:.0f}s · 综合成本 {p.cost:.4f}，等待司机应答",
                )
            db.commit()
    if row.config_json.get("automatic"):
        offers = list(
            db.scalars(
                select(DispatchOffer)
                .join(RideOrder, RideOrder.id == DispatchOffer.order_id)
                .join(RouteQuote, RouteQuote.id == RideOrder.quote_id)
                .where(
                    RouteQuote.network_id == row.network_id,
                    DispatchOffer.status == "PENDING",
                    DispatchOffer.created_at <= now - timedelta(seconds=4),
                )
            )
        )
        simulated_ids = {d["driver_id"] for d in row.fleet_json if d["simulated"]}
        for offer in offers:
            if offer.driver_id in simulated_ids:
                order = db.get(RideOrder, offer.order_id, populate_existing=True)
                respond(
                    db,
                    row,
                    user,
                    CityRespond(
                        driver_id=str(offer.driver_id),
                        order_id=str(order.id),
                        expected_version=order.version,
                        action="ACCEPT",
                    ),
                    f"city-auto-{offer.id}",
                    internal=True,
                )
    return state(db, row, user)


def respond(db, row, user, body: CityRespond, key, *, internal=False):
    entry = next((d for d in row.fleet_json if str(d["driver_id"]) == body.driver_id), None)
    if entry is None or not (
        entry["account_id"] == user.account.id
        or (entry["simulated"] and (user.account.id == row.owner_id or internal))
    ):
        raise denied()
    order = db.get(RideOrder, int(body.order_id))
    if order is None or db.get(RouteQuote, order.quote_id).network_id != row.network_id:
        raise denied()
    replay = db.scalar(
        select(RequestDedup).where(
            RequestDedup.account_scope == str(entry["account_id"]),
            RequestDedup.request_key == key,
            RequestDedup.action == ("order.accept" if body.action == "ACCEPT" else "offer.reject"),
        )
    )
    if body.action == "REJECT" and order.version != body.expected_version and not replay:
        raise service.conflict(order)
    driver = db.get(DriverProfile, entry["driver_id"])
    principal = user
    session = None
    if entry["simulated"]:
        account = db.get(UserAccount, entry["account_id"])
        session = AuthSession(
            account_id=account.id,
            token_digest=secrets.token_hex(32),
            session_version=account.session_version,
            expires_at=utcnow() + timedelta(minutes=1),
        )
        db.add(session)
        db.commit()
        principal = Principal(account, session)
    offer = db.scalar(
        select(DispatchOffer)
        .where(DispatchOffer.driver_id == driver.id, DispatchOffer.order_id == order.id)
        .order_by(DispatchOffer.id.desc())
        .limit(1)
    )
    if body.action == "REJECT":
        if not offer or offer.order_id != order.id:
            raise service.conflict(order)
        schedule.reject(db, principal, str(offer.id), RejectOfferRequest(reason="模拟司机拒绝指派"), key)
    else:
        service.accept(
            db,
            principal,
            body.order_id,
            AcceptOrderRequest(
                expected_version=body.expected_version,
                offer_id=str(offer.id) if offer and offer.order_id == order.id else None,
            ),
            key,
        )
    if session:
        session.revoked_at = utcnow()
    db.refresh(row, with_for_update=True)
    note(
        row,
        "司机已接单" if body.action == "ACCEPT" else "司机拒绝指派",
        f"司机 {body.driver_id} · 订单 {body.order_id} · 已通过订单事务校验",
    )
    db.commit()
    return state(db, row, user)


def join(db, row, user):
    if user.account.role != "DRIVER":
        raise BusinessError(403, "FORBIDDEN", "请使用司机账号加入场景")
    paired = row.config_json.get("paired_driver_account")
    if paired and (user.account.id != paired or settings.app_env != "development"):
        raise denied()
    driver = db.scalar(select(DriverProfile).where(DriverProfile.account_id == user.account.id))
    if driver and any(e["account_id"] == user.account.id for e in row.fleet_json):
        return state(db, row, user)
    if not driver or driver.busy_order_id or driver.pending_offer_id:
        raise BusinessError(409, "DRIVER_INELIGIBLE", "请先结束当前任务后再加入场景")
    vehicle = db.scalar(
        select(Vehicle).where(
            Vehicle.driver_id == driver.id,
            Vehicle.vehicle_type_id.in_(
                [
                    int(k)
                    for k in row.config_json.get(
                        "vehicle_type_ids", [row.config_json["vehicle_type_id"]]
                    )
                ]
            ),
            Vehicle.enabled.is_(True),
            Vehicle.approval_status == "APPROVED",
        )
    )
    if vehicle is None:
        raise BusinessError(409, "DRIVER_INELIGIBLE", "没有符合场景车型的已审核车辆")
    # A real driver belongs to at most one scene. Remove old membership before moving.
    for previous in db.scalars(select(CityScenario).order_by(CityScenario.id).with_for_update()):
        previous.fleet_json = [d for d in previous.fleet_json if d["account_id"] != user.account.id]
    enroll_driver(db, row, user, driver, vehicle)
    db.commit()
    return state(db, row, user)


def enroll_driver(db, row, user, driver, vehicle):
    # The caller commits membership, shift and simulated location together.
    original_preference = driver.dispatch_preference
    update_shift(db, user, OnlineRequest(online=True, vehicle_id=str(vehicle.id)))
    loc = db.get(DriverLocation, driver.id)
    if loc is None:
        loc = DriverLocation(driver_id=driver.id)
        db.add(loc)
    loc.longitude, loc.latitude = (
        row.config_json["center"]["longitude"],
        row.config_json["center"]["latitude"],
    )
    loc.coord_system, loc.source, loc.collected_at, loc.received_at = (
        "GCJ02",
        "SIMULATED",
        utcnow(),
        utcnow(),
    )
    if row.config_json.get("paired_driver_account"):
        close = PointDTO.model_validate(
            row.config_json.get("driver_pickup") or row.config_json["center"]
        )
        loc.longitude, loc.latitude = close.longitude, close.latitude
    db.refresh(row, with_for_update=True)
    driver.dispatch_preference = "BOTH"
    row.fleet_json = [
        *row.fleet_json,
        {
            "driver_id": driver.id,
            "account_id": user.account.id,
            "simulated": False,
            "preference": "HALL",
            "original_dispatch_preference": original_preference,
        },
    ]
    note(row, "司机加入场景", user.account.display_name + " · 已启用模拟位置，请在司机端应答")
    db.flush()


def leave(db, user):
    if user.account.role != "DRIVER":
        raise BusinessError(403, "FORBIDDEN", "仅司机可退出已加入场景")
    db.get(UserAccount, user.account.id, with_for_update=True)
    from app.modules.driver.workspace import membership

    current_scene = membership(db, user.account.id)
    if current_scene is None:
        return {"left": True}
    driver = db.scalar(
        select(DriverProfile).where(DriverProfile.account_id == user.account.id).with_for_update()
    )
    if driver is None or driver.busy_order_id or driver.pending_offer_id:
        raise BusinessError(409, "STATE_CONFLICT", "请先完成模拟行程或处理待应答指派")
    for row in db.scalars(select(CityScenario).order_by(CityScenario.id).with_for_update()):
        entry = next((e for e in row.fleet_json if e["account_id"] == user.account.id), None)
        if entry and entry.get("original_dispatch_preference"):
            driver.dispatch_preference = entry["original_dispatch_preference"]
        row.fleet_json = [e for e in row.fleet_json if e["account_id"] != user.account.id]
    # Do not reuse synthetic coordinates or an online simulator shift as real supply.
    loc = db.get(DriverLocation, driver.id)
    if loc:
        db.delete(loc)
    set_online(db, user, OnlineRequest(online=False))
    db.commit()
    return {"left": True}
