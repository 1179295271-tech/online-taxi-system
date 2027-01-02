from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Header, Query, Request, Response
from pydantic import AwareDatetime, Field, field_validator
from sqlalchemy import func, select

from app.common.contracts import ContractModel, IdempotencyKey, Identifier
from app.core.dependencies import DB, Role, User, require
from app.core.http import BusinessError, Result, ok
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import MapPoint
from app.modules.auth.models import UserAccount
from app.modules.auth.service import utcnow
from app.modules.driver.models import DriverProfile
from app.modules.intelligent.models import DemoJourney, RouteQuote
from app.modules.intelligent.schemas import PlaceDTO
from app.modules.order.modes import simulated_order_ids
from app.modules.passenger.map_router import Latitude, Longitude
from app.modules.passenger.models import SavedPlace

from .destination import ChangeDestination, DestinationPreview, change_destination, preview_destination
from .live import LiveGuidance, guidance
from .models import OrderMessage, RideOrder, TripSample
from .read import aware, effective_route, order_dto, owned, pk
from .schemas import OrderDTO

router = APIRouter(tags=["实时行程与常用地址"])
Key = Annotated[IdempotencyKey, Header(alias="Idempotency-Key")]


@router.get(
    "/admin/map/static-map",
    response_class=Response,
    summary="管理员行程监控底图",
    responses={
        200: {
            "content": {
                "image/png": {"schema": {"type": "string", "format": "binary"}},
                "image/jpeg": {"schema": {"type": "string", "format": "binary"}},
            }
        }
    },
)
def admin_map(
    db: DB,
    user: User,
    longitude: Longitude,
    latitude: Latitude,
    coord_system: Literal["GCJ02"],
    zoom: Annotated[int, Query(ge=1, le=17)],
    width: Annotated[int, Query(ge=100, le=1024)] = 640,
    height: Annotated[int, Query(ge=100, le=1024)] = 400,
):
    require(Role.ADMIN)(user)
    db.commit()
    content, mime = amap.static_map(
        MapPoint(longitude=longitude, latitude=latitude, coord_system=coord_system), zoom, width, height
    )
    return Response(content, media_type=mime, headers={"X-Content-Type-Options": "nosniff"})


@router.get(
    "/me/active-order",
    response_model=Result[OrderDTO | None],
    summary="恢复本人未完成即时行程，不受历史分页影响",
)
def active_order(
    request: Request, db: DB, user: User, mode: Literal["REAL", "SIMULATION", "ALL"] = "REAL"
):
    require(Role.PASSENGER)(user)
    query = select(RideOrder)
    scene_orders = simulated_order_ids()
    if mode != "ALL":
        query = query.where(
            RideOrder.id.in_(scene_orders) if mode == "SIMULATION" else ~RideOrder.id.in_(scene_orders)
        )
    row = db.scalar(
        query.where(
            RideOrder.passenger_id == user.account.id,
            RideOrder.status.not_in(("SCHEDULED", "COMPLETED", "CANCELLED")),
        )
        .order_by((RideOrder.status == "IN_TRIP").desc(), RideOrder.id.desc())
        .limit(1)
    )
    return ok(request, order_dto(db, row, viewer=user.account) if row else None)


class PassengerDropoff(ContractModel):
    order_id: Identifier
    place: PlaceDTO


@router.get("/me/latest-dropoff", response_model=Result[PassengerDropoff | None])
def latest_dropoff(request: Request, db: DB, user: User):
    """本次登录以来最近一次结束行程的下车点，含待支付和已支付行程。"""
    require(Role.PASSENGER)(user)
    order = db.scalar(
        select(RideOrder)
        .where(
            RideOrder.passenger_id == user.account.id,
            RideOrder.status.in_(("WAIT_PAYMENT", "COMPLETED")),
            RideOrder.ended_at >= user.session.created_at,
        )
        .order_by(RideOrder.ended_at.desc(), RideOrder.id.desc())
        .limit(1)
    )
    if order is None:
        return ok(request, None)
    snapshot = effective_route(order, db.get(RouteQuote, order.quote_id))
    place = PlaceDTO.model_validate(snapshot["destination"])
    run = db.get(DemoJourney, order.id)
    if (
        run
        and float(run.travelled_m) + 0.001
        < (order.destination_change_json or {}).get("offset_m", 0) + run.route_json["distance_m"]
    ):
        # Drivers can end a paused ride before reaching its planned destination.
        sample = db.scalar(
            select(TripSample)
            .where(TripSample.order_id == order.id, TripSample.quality == "VALID")
            .order_by(TripSample.seq_no.desc())
            .limit(1)
        )
        if sample:
            place = PlaceDTO(
                name="上次下车点",
                longitude=sample.longitude,
                latitude=sample.latitude,
                coord_system=sample.coord_system,
            )
    return ok(request, PassengerDropoff(order_id=str(order.id), place=place))


@router.post(
    "/orders/{id}/destination", response_model=Result[OrderDTO], summary="乘客修改行驶中的目的地"
)
def update_destination(
    request: Request, db: DB, user: User, id: Identifier, body: ChangeDestination, key: Key
):
    require(Role.PASSENGER)(user)
    return ok(request, change_destination(db, user, id, body, key))


@router.post(
    "/orders/{id}/destination/preview",
    response_model=Result[DestinationPreview],
    summary="改道前对比两条路线的预估费用和到达时间",
)
def destination_preview(request: Request, db: DB, user: User, id: Identifier, body: ChangeDestination):
    require(Role.PASSENGER)(user)
    return ok(request, preview_destination(db, user, id, body))


class DispatchPreference(ContractModel):
    mode: Literal["PLATFORM", "HALL", "BOTH"]


@router.get(
    "/drivers/me/dispatch-preference",
    response_model=Result[DispatchPreference],
    summary="本人常规接单偏好",
)
def get_preference(request: Request, db: DB, user: User):
    require(Role.DRIVER)(user)
    row = db.scalar(select(DriverProfile).where(DriverProfile.account_id == user.account.id))
    if row is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "司机档案不存在")
    return ok(request, DispatchPreference(mode=row.dispatch_preference))


@router.post(
    "/drivers/me/dispatch-preference",
    response_model=Result[DispatchPreference],
    summary="本人切换平台派单、抢单或兼收",
)
def set_preference(request: Request, db: DB, user: User, body: DispatchPreference):
    require(Role.DRIVER)(user)
    db.get(UserAccount, user.account.id, with_for_update=True)
    row = db.scalar(
        select(DriverProfile).where(DriverProfile.account_id == user.account.id).with_for_update()
    )
    if row is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "司机档案不存在")
    if row.dispatch_preference != body.mode:
        if row.busy_order_id is not None or row.pending_offer_id is not None:
            raise BusinessError(409, "STATE_CONFLICT", "请先处理当前指派或完成正在执行的行程")
        row.dispatch_preference = body.mode
        row.version += 1
    db.commit()
    return ok(request, body)


class SavedPlaceInput(ContractModel):
    label: str = Field(min_length=1, max_length=32)
    city: str = Field(min_length=1, max_length=40)
    place: PlaceDTO

    @field_validator("label", "city")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Required text")
        return value.strip()


class SavedPlaceDTO(SavedPlaceInput):
    id: Identifier


def place_dto(row):
    return SavedPlaceDTO(
        id=str(row.id),
        label=row.label,
        city=row.city,
        place=PlaceDTO(
            name=row.name,
            longitude=float(row.longitude),
            latitude=float(row.latitude),
            coord_system="GCJ02",
        ),
    )


@router.get("/me/places", response_model=Result[list[SavedPlaceDTO]], summary="本人常用地址")
def places(request: Request, db: DB, user: User):
    require(Role.PASSENGER)(user)
    rows = db.scalars(
        select(SavedPlace).where(SavedPlace.account_id == user.account.id).order_by(SavedPlace.id)
    )
    return ok(request, [place_dto(row) for row in rows])


@router.post("/me/places", response_model=Result[SavedPlaceDTO], summary="按标签保存或更新本人常用地址")
def save_place(request: Request, db: DB, user: User, body: SavedPlaceInput):
    require(Role.PASSENGER)(user)
    if body.place.coord_system != "GCJ02":
        raise BusinessError(422, "INVALID_COORDINATE", "常用地址须为 GCJ02 坐标")
    # Serialise per-account upserts, including the maximum-count check.
    db.get(UserAccount, user.account.id, with_for_update=True)
    row = db.scalar(
        select(SavedPlace).where(
            SavedPlace.account_id == user.account.id, SavedPlace.label == body.label
        )
    )
    if row is None:
        count = db.scalar(
            select(func.count()).select_from(SavedPlace).where(SavedPlace.account_id == user.account.id)
        )
        if count >= 20:
            raise BusinessError(409, "PLACE_LIMIT", "最多保存20个常用地址，请先删除不再使用的地址")
        row = SavedPlace(account_id=user.account.id, label=body.label, created_at=utcnow())
        db.add(row)
    row.name, row.city = body.place.name, body.city
    row.longitude, row.latitude = body.place.longitude, body.place.latitude
    db.commit()
    return ok(request, place_dto(row))


@router.delete("/me/places/{id}", response_model=Result[bool], summary="删除本人常用地址")
def delete_place(request: Request, db: DB, user: User, id: Identifier):
    require(Role.PASSENGER)(user)
    row = db.get(SavedPlace, pk(db, id))
    if row is None or row.account_id != user.account.id:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "地址不存在")
    db.delete(row)
    db.commit()
    return ok(request, True)


class MessageInput(ContractModel):
    content: str = Field(min_length=1, max_length=500)

    @field_validator("content")
    @classmethod
    def nonblank(cls, value):
        if not value.strip():
            raise ValueError("Message cannot be blank")
        return value.strip()


class MessageDTO(ContractModel):
    id: Identifier
    sender: Literal["PASSENGER", "DRIVER"]
    mine: bool
    content: str
    created_at: AwareDatetime


def message_dto(row, order, account):
    return MessageDTO(
        id=str(row.id),
        sender="PASSENGER" if row.sender_id == order.passenger_id else "DRIVER",
        mine=row.sender_id == account.id,
        content=row.content,
        created_at=aware(row.created_at),
    )


@router.get(
    "/orders/{id}/messages",
    response_model=Result[list[MessageDTO]],
    summary="订单司乘消息，按ID增量读取",
)
def messages(
    request: Request,
    db: DB,
    user: User,
    id: Identifier,
    after: Annotated[str, Query(pattern=r"^(0|[1-9][0-9]{0,19})$")] = "0",
):
    require(Role.PASSENGER, Role.DRIVER)(user)
    order = owned(db, user.account, db.get(RideOrder, pk(db, id)))
    rows = db.scalars(
        select(OrderMessage)
        .where(
            OrderMessage.order_id == order.id,
            OrderMessage.id
            > min(int(after), 2**63 - 1 if db.get_bind().dialect.name == "sqlite" else 2**64 - 1),
        )
        .order_by(OrderMessage.id)
        .limit(100)
    )
    return ok(request, [message_dto(row, order, user.account) for row in rows])


@router.post(
    "/orders/{id}/messages",
    response_model=Result[MessageDTO],
    summary="司乘发送消息，原键重试不重复发送",
)
def send_message(request: Request, db: DB, user: User, id: Identifier, body: MessageInput, key: Key):
    require(Role.PASSENGER, Role.DRIVER)(user)
    # Account -> order lock order; message keys are sender-scoped.
    db.get(UserAccount, user.account.id, with_for_update=True)
    order = owned(db, user.account, db.get(RideOrder, pk(db, id), with_for_update=True))
    existing = db.scalar(
        select(OrderMessage).where(
            OrderMessage.order_id == order.id,
            OrderMessage.sender_id == user.account.id,
            OrderMessage.request_key == key,
        )
    )
    if existing:
        if existing.content != body.content:
            raise BusinessError(409, "IDEMPOTENCY_CONFLICT", "同一消息请求键不能改变内容")
        return ok(request, message_dto(existing, order, user.account))
    if not order.driver_id or order.status not in ("ACCEPTED", "ARRIVED", "IN_TRIP"):
        raise BusinessError(409, "STATE_CONFLICT", "仅接单后至行程结束前可发送消息")
    recent = db.scalar(
        select(func.count())
        .select_from(OrderMessage)
        .where(
            OrderMessage.sender_id == user.account.id,
            OrderMessage.created_at > utcnow() - timedelta(minutes=1),
        )
    )
    if recent >= 30:
        raise BusinessError(429, "MESSAGE_LIMIT", "消息发送过于频繁，请稍后重试")
    row = OrderMessage(
        order_id=order.id,
        sender_id=user.account.id,
        request_key=key,
        content=body.content,
        created_at=utcnow(),
    )
    db.add(row)
    db.commit()
    return ok(request, message_dto(row, order, user.account))


@router.get(
    "/orders/{id}/guidance",
    response_model=Result[LiveGuidance],
    summary="本人行程实时接驾或剩余道路路线与ETA",
)
def live_guidance(request: Request, db: DB, user: User, id: Identifier, scenario_id: str | None = None):
    return ok(request, guidance(db, user, id, scenario_id))
