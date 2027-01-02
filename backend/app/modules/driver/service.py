"""C03 driver profile summary, material submissions and eligibility lookup."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError, Page
from app.modules.admin.models import VehicleType
from app.modules.auth import files as auth_files
from app.modules.auth.models import UserAccount
from app.modules.auth.service import Principal, utcnow
from app.modules.driver.models import (
    DriverLocation,
    DriverProfile,
    DriverShift,
    QualificationSubmission,
    Vehicle,
)
from app.modules.driver.ports import EligibilityReason
from app.modules.driver.schemas import (
    DriverProfileDTO,
    HallOrderSummary,
    LocationAcceptedDTO,
    LocationStatus,
    LocationUploadRequest,
    MaterialReviewSummary,
    MaterialType,
    OnlineRequest,
    OnlineStatusDTO,
    PendingOfferDTO,
    QualificationSubmissionDTO,
    ReviewStatus,
    SubmitMaterialsRequest,
    VehicleSummaryDTO,
)
from app.modules.intelligent.models import CityScenario, RouteQuote
from app.modules.intelligent.schemas import CoordinateSystem
from app.modules.order.models import DispatchOffer, OutboxEvent, RideOrder, TripSample
from app.modules.order.observation import trip_observations
from app.modules.order.ports import DriverEligibility, EligibilityRequest
from app.modules.order.read import TRACKED_STATUSES
from app.modules.order.schemas import OrderStatus, PositionDTO
from app.modules.passenger.ratings import driver_scores


def aware(moment: datetime | None) -> datetime | None:
    if moment is None:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def submission_dto(row: QualificationSubmission) -> QualificationSubmissionDTO:
    """Pending submissions hide reviewer fields (claimed handler is not a conclusion)."""
    pending = row.status == ReviewStatus.PENDING.value
    return QualificationSubmissionDTO(
        id=str(row.id),
        account_id=str(row.account_id),
        material_type=row.material_type,
        file_id=str(row.file_id),
        vehicle_id=str(row.vehicle_id) if row.vehicle_id is not None else None,
        version_no=row.version_no,
        status=row.status,
        reviewer_id=None if pending or row.reviewer_id is None else str(row.reviewer_id),
        reviewed_at=None if pending else aware(row.reviewed_at),
        opinion=None if pending else row.opinion,
        created_at=aware(row.created_at),
    )


def _profile(db: Session, account) -> DriverProfile:
    profile = db.scalar(select(DriverProfile).filter_by(account_id=account.id))
    if profile is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "暂无司机档案")
    return profile


def _vehicle_type(db: Session, vehicle_type_id: str) -> VehicleType:
    kind = db.get(VehicleType, int(vehicle_type_id))
    if kind is None or not kind.enabled:
        raise BusinessError(422, "INVALID_ARGUMENT", "车型不存在或已停用")
    return kind


def build_profile(db: Session, principal: Principal) -> DriverProfileDTO:
    account = principal.account
    profile = _profile(db, account)
    vehicles = db.scalars(select(Vehicle).filter_by(driver_id=profile.id).order_by(Vehicle.id)).all()
    latest = db.scalar(
        select(QualificationSubmission)
        .filter_by(account_id=account.id, material_type=MaterialType.IDENTITY.value)
        .order_by(QualificationSubmission.version_no.desc(), QualificationSubmission.id.desc())
        .limit(1)
    )
    summary = []
    if latest is not None:
        pending = latest.status == ReviewStatus.PENDING.value
        summary.append(
            MaterialReviewSummary(
                material_type=MaterialType.IDENTITY,
                version_no=latest.version_no,
                status=latest.status,
                opinion=None if pending else latest.opinion,
                reviewed_at=None if pending else aware(latest.reviewed_at),
            )
        )
    pending = None
    offer = db.get(DispatchOffer, profile.pending_offer_id) if profile.pending_offer_id else None
    order = db.get(RideOrder, offer.order_id) if offer else None
    if (
        offer
        and offer.driver_id == profile.id
        and offer.status == "PENDING"
        and order
        and order.status == "OFFERED"
        and offer.deadline > utcnow()
        and order.accept_deadline > utcnow()
    ):
        quote = db.get(RouteQuote, order.quote_id)
        pending = PendingOfferDTO(
            id=str(offer.id),
            order_id=str(order.id),
            expected_version=order.version,
            deadline=aware(offer.deadline),
            appointment_at=aware(order.appointment_at),
            origin=quote.locations_json["origin"],
            destination=quote.locations_json["destination"],
            estimated_fare=quote.fare_json["total"],
        )
    scores = driver_scores(db, profile.id)
    return DriverProfileDTO(
        average_score=scores.get(False),
        simulation_average_score=scores.get(True),
        driver_id=str(profile.id),
        qualification_status=profile.qualification_status,
        online=profile.online,
        active_vehicle_id=(
            str(profile.active_vehicle_id) if profile.active_vehicle_id is not None else None
        ),
        vehicles=[
            VehicleSummaryDTO(
                id=str(vehicle.id),
                vehicle_type_id=str(vehicle.vehicle_type_id),
                plate_no=vehicle.plate_no,
                approval_status=vehicle.approval_status,
                enabled=vehicle.enabled,
            )
            for vehicle in vehicles
        ],
        review_summary=summary,
        pending_offer=pending,
    )


def submit_materials(
    db: Session, principal: Principal, body: SubmitMaterialsRequest
) -> QualificationSubmissionDTO:
    """Driver submits driving-licence or vehicle material; identity uses POST /me/identity."""
    account = principal.account
    profile = _profile(db, account)
    if body.material_type == MaterialType.IDENTITY:
        raise BusinessError(422, "INVALID_ARGUMENT", "实名材料请通过 /me/identity 提交")
    auth_files.get_owned(db, principal, body.file_id, body.material_type.value)
    vehicle_id = None
    if body.material_type == MaterialType.VEHICLE:
        kind = _vehicle_type(db, body.vehicle.vehicle_type_id)
        vehicle = db.scalar(select(Vehicle).filter_by(plate_no=body.vehicle.plate_no))
        if vehicle is None:
            vehicle = Vehicle(
                driver_id=profile.id,
                vehicle_type_id=kind.id,
                plate_no=body.vehicle.plate_no,
                approval_status=ReviewStatus.PENDING.value,
                enabled=True,
            )
            db.add(vehicle)
            db.flush()
        elif vehicle.driver_id != profile.id:
            raise BusinessError(409, "PLATE_IN_USE", "该车牌已被其他车辆登记")
        vehicle_id = vehicle.id
    next_no = (
        db.scalar(
            select(func.max(QualificationSubmission.version_no)).filter_by(
                account_id=account.id, material_type=body.material_type.value
            )
        )
        or 0
    ) + 1
    row = QualificationSubmission(
        account_id=account.id,
        vehicle_id=vehicle_id,
        material_type=body.material_type.value,
        file_id=int(body.file_id),
        version_no=next_no,
        status=ReviewStatus.PENDING.value,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return submission_dto(row)


def list_materials(
    db: Session,
    principal: Principal,
    *,
    material_type: MaterialType | None = None,
    status: ReviewStatus | None = None,
    page: int = 1,
    page_size: int = 20,
) -> Page[QualificationSubmissionDTO]:
    stmt = select(QualificationSubmission).where(
        QualificationSubmission.account_id == principal.account.id
    )
    if material_type is not None:
        stmt = stmt.where(QualificationSubmission.material_type == material_type.value)
    if status is not None:
        stmt = stmt.where(QualificationSubmission.status == status.value)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.scalars(
        stmt.order_by(QualificationSubmission.id.desc()).offset((page - 1) * page_size).limit(page_size)
    ).all()
    return Page[QualificationSubmissionDTO](
        items=[submission_dto(row) for row in rows],
        page=page,
        page_size=page_size,
        total=total,
    )


class DriverEligibilityService:
    """C01 driver.ports.DriverEligibilityService: read-only inspection for D03/D04/D09.

    The caller owns the transaction and the lock order; validate_locked assumes the caller
    already holds the driver/vehicle/order locks. Reservation-window conflicts and 15-second
    location freshness are checked by D09/C05 callers (see docs)."""

    def inspect(self, db: Session, request: EligibilityRequest) -> DriverEligibility:
        profile = db.get(DriverProfile, int(request.driver_id))
        reasons: list[str] = []
        vehicle_id = None
        if profile is None:
            reasons.append(EligibilityReason.QUALIFICATION_INVALID.value)
        else:
            if profile.qualification_status != ReviewStatus.APPROVED.value:
                reasons.append(EligibilityReason.QUALIFICATION_INVALID.value)
            if not profile.online:
                reasons.append(EligibilityReason.DRIVER_OFFLINE.value)
            if profile.busy_order_id is not None:
                reasons.append(EligibilityReason.DRIVER_BUSY.value)
            if profile.pending_offer_id is not None:
                reasons.append(EligibilityReason.PENDING_OFFER.value)
            vehicle = (
                db.get(Vehicle, profile.active_vehicle_id)
                if profile.active_vehicle_id is not None
                else None
            )
            if (
                vehicle is None
                or not vehicle.enabled
                or vehicle.approval_status != ReviewStatus.APPROVED.value
                or str(vehicle.vehicle_type_id) != request.vehicle_type_id
            ):
                reasons.append(EligibilityReason.VEHICLE_UNAVAILABLE.value)
            else:
                vehicle_id = str(vehicle.id)
        return DriverEligibility(
            driver_id=request.driver_id,
            vehicle_id=vehicle_id,
            eligible=not reasons,
            reason_codes=reasons,
        )

    def validate_locked(self, db: Session, request: EligibilityRequest) -> DriverEligibility:
        return self.inspect(db, request)


driver_eligibility = DriverEligibilityService()

# ---------------- C04 online switching, hall and latest location ----------------

LOCATION_FRESH = timedelta(seconds=15)


def _open_shift(db: Session, driver_id: int) -> DriverShift | None:
    return db.scalar(
        select(DriverShift)
        .where(DriverShift.driver_id == driver_id, DriverShift.offline_at.is_(None))
        .order_by(DriverShift.id.desc())
        .limit(1)
    )


def _close_open_shifts(db: Session, driver_id: int, now: datetime) -> None:
    db.execute(
        update(DriverShift)
        .where(DriverShift.driver_id == driver_id, DriverShift.offline_at.is_(None))
        .values(offline_at=now)
    )


def _ineligible(message: str, *reasons: EligibilityReason) -> BusinessError:
    return BusinessError(
        409,
        "DRIVER_INELIGIBLE",
        message,
        {"reason_codes": [reason.value for reason in reasons]},
    )


def set_online(db: Session, principal: Principal, body: OnlineRequest) -> OnlineStatusDTO:
    result = update_shift(db, principal, body)
    db.commit()
    return result


def update_shift(db: Session, principal: Principal, body: OnlineRequest) -> OnlineStatusDTO:
    """出车/收车：校验资质与当班车辆，班次写入 driver_shift；同状态重放返回当前结果。"""
    profile = db.scalar(
        select(DriverProfile).filter_by(account_id=principal.account.id).with_for_update()
    )
    if profile is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "暂无司机档案")
    now = utcnow()
    if profile.pending_offer_id is not None:
        raise _ineligible("请先应答当前指派，再切换出车状态", EligibilityReason.PENDING_OFFER)
    if body.online:
        if profile.qualification_status != ReviewStatus.APPROVED.value:
            raise _ineligible("资质未审核通过，暂不能出车", EligibilityReason.QUALIFICATION_INVALID)
        if profile.busy_order_id is not None:
            raise BusinessError(409, "DRIVER_BUSY", "有进行中的订单，暂不能切换出车状态")
        vehicle = db.get(Vehicle, int(body.vehicle_id))
        if vehicle is None or vehicle.driver_id != profile.id:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "车辆不存在")
        kind = db.get(VehicleType, vehicle.vehicle_type_id)
        if (
            not vehicle.enabled
            or vehicle.approval_status != ReviewStatus.APPROVED.value
            or kind is None
            or not kind.enabled
        ):
            raise _ineligible("车辆未通过审核或已停用", EligibilityReason.VEHICLE_UNAVAILABLE)
        if profile.online and profile.active_vehicle_id == vehicle.id:
            shift = _open_shift(db, profile.id)
            return OnlineStatusDTO(
                driver_id=str(profile.id),
                online=True,
                active_vehicle_id=str(vehicle.id),
                online_at=aware(shift.online_at) if shift is not None else aware(now),
                eligible_until=aware(shift.eligible_until) if shift is not None else None,
            )
        _close_open_shifts(db, profile.id, now)
        profile.online = True
        profile.active_vehicle_id = vehicle.id
        profile.version += 1
        db.add(DriverShift(driver_id=profile.id, vehicle_id=vehicle.id, online_at=now))
        db.flush()
        return OnlineStatusDTO(
            driver_id=str(profile.id),
            online=True,
            active_vehicle_id=str(vehicle.id),
            online_at=aware(now),
            eligible_until=None,
        )
    if profile.busy_order_id is not None:
        raise BusinessError(409, "DRIVER_BUSY", "有进行中的订单，暂不能收车")
    if not profile.online:
        return OnlineStatusDTO(
            driver_id=str(profile.id),
            online=False,
            active_vehicle_id=None,
            online_at=None,
            eligible_until=None,
        )
    _close_open_shifts(db, profile.id, now)
    profile.online = False
    profile.active_vehicle_id = None
    profile.version += 1
    db.flush()
    return OnlineStatusDTO(
        driver_id=str(profile.id),
        online=False,
        active_vehicle_id=None,
        online_at=None,
        eligible_until=None,
    )


def location_fresh(row: DriverLocation | None, now: datetime) -> bool:
    return row is not None and row.received_at > now - LOCATION_FRESH


class DriverLocationService:
    """C01 driver.ports.LocationService: 最新位置；缺失或超过15秒未更新时返回 None。"""

    def latest(
        self, db: Session, driver_id: str, *, as_of: datetime | None = None
    ) -> PositionDTO | None:
        text = str(driver_id)
        row = db.get(DriverLocation, int(text)) if text.isdigit() else None
        # D09 evaluates the whole batch at one UTC instant, including the 15s boundary.
        if as_of is None:
            if not location_fresh(row, utcnow()):
                return None
        elif row is None or not as_of - LOCATION_FRESH <= row.received_at <= as_of:
            return None
        return PositionDTO(
            longitude=float(row.longitude),
            latitude=float(row.latitude),
            coord_system=row.coord_system,
            source=row.source,
            collected_at=aware(row.collected_at),
            received_at=aware(row.received_at),
        )


driver_locations = DriverLocationService()


def hall(
    db: Session, principal: Principal, *, page: int = 1, page_size: int = 20
) -> Page[HallOrderSummary]:
    """接单大厅：只列当前司机车型可抢的待派单；资格与位置过滤同接单复核规则。"""
    from app.modules.intelligent.experience_fleet import scene_for_driver, vehicle_for_pair

    from .workspace import membership, real_candidate

    paired = scene_for_driver(db, principal.account.id)
    member = membership(db, principal.account.id)
    if member and member != paired:
        raise BusinessError(409, "SIMULATION_ACTIVE", "请先退出模拟场景，再进入实际抢单大厅")
    profile = _profile(db, principal.account)
    reasons: list[EligibilityReason] = []
    if profile.dispatch_preference == "PLATFORM":
        raise BusinessError(409, "STATE_CONFLICT", "当前仅接收平台派单，请先切换抢单或兼收模式")
    if profile.qualification_status != ReviewStatus.APPROVED.value:
        reasons.append(EligibilityReason.QUALIFICATION_INVALID)
    if not paired and (not profile.online or profile.active_vehicle_id is None):
        reasons.append(EligibilityReason.DRIVER_OFFLINE)
    vehicle = (
        db.get(Vehicle, profile.active_vehicle_id) if profile.active_vehicle_id is not None else None
    )
    if paired and vehicle is None:
        _, vehicle, _ = vehicle_for_pair(db)
    kind = db.get(VehicleType, vehicle.vehicle_type_id) if vehicle is not None else None
    if (
        vehicle is None
        or not vehicle.enabled
        or vehicle.approval_status != ReviewStatus.APPROVED.value
        or kind is None
        or not kind.enabled
    ):
        reasons.append(EligibilityReason.VEHICLE_UNAVAILABLE)
    if profile.busy_order_id is not None:
        reasons.append(EligibilityReason.DRIVER_BUSY)
    if profile.pending_offer_id is not None:
        reasons.append(EligibilityReason.PENDING_OFFER)
    if reasons:
        raise BusinessError(
            409,
            "DRIVER_INELIGIBLE",
            "当前不满足听单条件",
            {"reason_codes": [reason.value for reason in reasons]},
        )
    now = utcnow()
    location = db.get(DriverLocation, profile.id)
    real_hall = profile.online and not member and location_fresh(location, now)
    if not real_hall and not paired:
        raise BusinessError(
            409,
            "LOCATION_STALE",
            "司机位置未更新或已过期，请先上报位置",
            {"reason_codes": [EligibilityReason.LOCATION_STALE.value]},
        )
    query = (
        select(RideOrder)
        .join(UserAccount, UserAccount.id == RideOrder.passenger_id)
        .where(
            RideOrder.status == OrderStatus.DISPATCHING.value,
            RideOrder.vehicle_type_id == vehicle.vehicle_type_id,
            RideOrder.accept_deadline > now,
            UserAccount.status == "ACTIVE",
            ~select(DispatchOffer.id)
            .where(
                DispatchOffer.order_id == RideOrder.id,
                DispatchOffer.driver_id == profile.id,
                DispatchOffer.status.in_(("REJECTED", "TIMEOUT")),
            )
            .exists(),
        )
    )
    regular = ~RideOrder.quote_id.in_(
        select(RouteQuote.id).where(RouteQuote.network_id.in_(select(CityScenario.network_id)))
    )
    if paired:
        paired_orders = RideOrder.quote_id.in_(
            select(RouteQuote.id).where(RouteQuote.network_id == paired.network_id)
        ) & (RideOrder.passenger_id == paired.owner_id)
        query = query.where((regular | paired_orders) if real_hall else paired_orders)
    else:
        query = query.where(regular)
    from app.modules.intelligent.models import RoadNetwork
    from app.modules.intelligent.schemas import PointDTO
    from app.modules.order.driving_quote import VERSION

    rows = []
    for row in db.scalars(query.order_by(RideOrder.accept_deadline, RideOrder.id)):
        quote = db.get(RouteQuote, row.quote_id)
        network = db.get(RoadNetwork, quote.network_id)
        origin = PointDTO.model_validate(
            {k: quote.locations_json["origin"][k] for k in ("longitude", "latitude", "coord_system")}
        )
        if network.version_tag == VERSION and not real_candidate(location, origin, now):
            continue
        rows.append(row)
    total = len(rows)
    rows = rows[(page - 1) * page_size : page * page_size]
    items = []
    for row in rows:
        quote = db.get(RouteQuote, row.quote_id)
        snapshot = quote.locations_json
        items.append(
            HallOrderSummary(
                paired_experience=bool(paired and quote.network_id == paired.network_id),
                id=str(row.id),
                order_no=row.order_no,
                status=row.status,
                version=row.version,
                vehicle_type_id=str(row.vehicle_type_id),
                origin=snapshot["origin"],
                destination=snapshot["destination"],
                appointment_at=aware(row.appointment_at),
                accept_deadline=aware(row.accept_deadline),
                created_at=aware(row.created_at),
                estimated_fare=quote.fare_json["total"],
            )
        )
    return Page[HallOrderSummary](items=items, page=page, page_size=page_size, total=total)


# ---------------- C05 location receive and trusted observation hand-off ----------------

LOCATION_CLOCK_SKEW = timedelta(seconds=5)


def _trip_observations():
    """C05 的观测转交入口：D04 已合入，直接返回真实 TripObservationService。"""
    return trip_observations


def _naive_utc(moment: datetime) -> datetime:
    return moment.astimezone(UTC).replace(tzinfo=None) if moment.tzinfo else moment


def record_location(
    db: Session, principal: Principal, body: LocationUploadRequest
) -> LocationAcceptedDTO:
    """C05 位置接收：校验出车/履约关系与采样；IN_TRIP 时把载客观测转交 D。

    锁序与 D 的履约命令一致：账户 → 司机 → 车辆 → 订单。位置逐点不推进订单版本。
    """
    now = utcnow()
    sampled = _naive_utc(body.collected_at)
    from .workspace import membership

    if body.source == "REAL" and membership(db, principal.account.id):
        raise BusinessError(409, "SIMULATION_ACTIVE", "模拟场景内不能上传真实定位，请先退出场景")
    if db.get_bind().dialect.name == "mysql":
        # Bind the sample and its replay key at the precision of DATETIME(3).
        sampled = sampled.replace(microsecond=sampled.microsecond // 1000 * 1000)
    if sampled > now + LOCATION_CLOCK_SKEW:
        raise BusinessError(422, "INVALID_OBSERVATION_TIME", "采样时间晚于服务器时间")
    if sampled < now - LOCATION_FRESH:
        raise BusinessError(422, "INVALID_OBSERVATION_TIME", "采样时间过早，请上报最新位置")
    if body.coord_system != CoordinateSystem.GCJ02.value:
        raise BusinessError(422, "INVALID_COORDINATE", "位置须使用约定显示坐标系 GCJ02")
    if body.source == "SIMULATED" and settings.app_env == "production":
        raise BusinessError(422, "INVALID_OBSERVATION_SOURCE", "生产环境不接受模拟位置")

    account = db.get(UserAccount, principal.account.id, populate_existing=True, with_for_update=True)
    profile = db.scalar(select(DriverProfile).filter_by(account_id=account.id).with_for_update())
    if profile is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "暂无司机档案")
    if not profile.online and profile.busy_order_id is None:
        raise BusinessError(409, "DRIVER_OFFLINE", "未出车，不能上传位置")
    if profile.active_vehicle_id is not None:
        db.get(Vehicle, profile.active_vehicle_id, with_for_update=True)
    order = None
    if profile.busy_order_id is not None:
        order = db.get(RideOrder, profile.busy_order_id, with_for_update=True)
        from app.modules.intelligent.models import DemoJourney

        if order is not None and db.get(DemoJourney, order.id, with_for_update=True):
            raise BusinessError(409, "SIMULATION_ACTIVE", "该订单的位置由模拟行程更新")
        if order is not None and order.driver_id != profile.id:
            raise BusinessError(409, "STATE_CONFLICT", "履约关系不一致，请刷新后重试")

    existing = db.get(DriverLocation, profile.id)
    duplicate = False
    if existing is not None:
        if sampled < existing.collected_at:
            raise BusinessError(422, "INVALID_OBSERVATION_TIME", "采样时间早于已接收的最新位置")
        if sampled == existing.collected_at:
            same = (
                float(existing.longitude) == body.longitude
                and float(existing.latitude) == body.latitude
                and existing.coord_system == body.coord_system.value
                and existing.source == body.source.value
            )
            if not same:
                raise BusinessError(409, "OBSERVATION_CONFLICT", "同一采样时间不能对应不同位置")
            duplicate = True

    status = LocationStatus.ACCEPTED
    if order is not None and order.status == OrderStatus.IN_TRIP.value:
        last = db.scalar(
            select(TripSample).filter_by(order_id=order.id).order_by(TripSample.seq_no.desc()).limit(1)
        )
        if (
            last is not None
            and last.sampled_at == sampled
            and float(last.longitude) == body.longitude
            and float(last.latitude) == body.latitude
            and last.source == body.source.value
        ):
            seq_no = last.seq_no
        else:
            seq_no = last.seq_no + 1 if last is not None else 0
        position = PositionDTO(
            longitude=body.longitude,
            latitude=body.latitude,
            coord_system=body.coord_system,
            source=body.source,
            collected_at=aware(sampled),
            received_at=aware(now),
        )
        receipt = _trip_observations().record(db, str(order.id), str(profile.id), seq_no, position)
        if getattr(receipt, "quality", "VALID") != "VALID":
            status = LocationStatus.SUSPECT

    if not duplicate:
        scoped_order_id = None
        if (
            order
            and order.status in TRACKED_STATUSES
            and order.accepted_at
            and sampled >= order.accepted_at
        ):
            scoped_order_id = order.id
            db.add(
                OutboxEvent(
                    event_key=f"position:{order.id}:{profile.id}:{sampled.isoformat()}",
                    aggregate_id=order.id,
                    event_type="driver_position",
                    payload_json={
                        "order_id": str(order.id),
                        "version": order.version,
                        "collected_at": aware(sampled).isoformat(),
                    },
                )
            )
        if existing is None:
            db.add(
                DriverLocation(
                    driver_id=profile.id,
                    order_id=scoped_order_id,
                    longitude=body.longitude,
                    latitude=body.latitude,
                    coord_system=body.coord_system.value,
                    collected_at=sampled,
                    received_at=now,
                    source=body.source.value,
                )
            )
        else:
            existing.order_id = scoped_order_id
            existing.longitude = body.longitude
            existing.latitude = body.latitude
            existing.coord_system = body.coord_system.value
            existing.collected_at = sampled
            existing.received_at = now
            existing.source = body.source.value
    db.commit()
    return LocationAcceptedDTO(
        received_at=aware(existing.received_at) if duplicate and existing else aware(now),
        status=status,
    )
