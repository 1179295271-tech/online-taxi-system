"""Real fleet visibility and mode boundaries. Never manufacture nearby supply."""

from datetime import timedelta

from sqlalchemy import select

from app.common.contracts import ContractModel, Identifier
from app.core.config import settings
from app.core.http import BusinessError
from app.modules.admin.models import VehicleType
from app.modules.auth.models import UserAccount
from app.modules.auth.service import utcnow
from app.modules.intelligent.models import CityScenario
from app.modules.intelligent.routing import ground_distance
from app.modules.intelligent.schemas import PointDTO
from app.modules.order.models import RideOrder
from app.modules.order.read import aware, order_dto
from app.modules.order.schemas import OrderDTO, PositionDTO

from .models import DriverLocation, DriverProfile, Vehicle


def membership(db, account_id):
    return next(
        (
            s
            for s in db.scalars(select(CityScenario))
            if any(e["account_id"] == account_id for e in s.fleet_json)
        ),
        None,
    )


def real_candidate(location, origin, now):
    return bool(
        location
        and location.source == "REAL"
        and location.coord_system == "GCJ02"
        and now - timedelta(seconds=15) <= location.collected_at <= now
        and now - timedelta(seconds=15) <= location.received_at <= now
        and ground_distance(
            PointDTO(
                longitude=float(location.longitude),
                latitude=float(location.latitude),
                coord_system="GCJ02",
            ),
            origin,
        )
        <= settings.pickup_radius_m
    )


class NearbyVehicle(ContractModel):
    id: Identifier
    position: PointDTO
    vehicle_type_id: Identifier


class RoadMotionPoint(ContractModel):
    elapsed_s: float
    position: PointDTO
    heading: float


class ExperienceVehicle(ContractModel):
    motion: list[RoadMotionPoint] | None = None
    id: str
    name: str
    position: PointDTO
    heading: float
    paired: bool
    vehicle_type_id: Identifier | None


class NearbyFleet(ContractModel):
    experience: list[ExperienceVehicle] | None = None
    vehicles: list[NearbyVehicle]
    radius_m: int
    updated_at: str


def nearby(db, origin):
    now = utcnow()
    members = {e["driver_id"] for s in db.scalars(select(CityScenario)) for e in s.fleet_json}
    rows = db.execute(
        select(DriverProfile, DriverLocation, Vehicle)
        .join(DriverLocation, DriverLocation.driver_id == DriverProfile.id)
        .join(Vehicle, Vehicle.id == DriverProfile.active_vehicle_id)
        .join(UserAccount, UserAccount.id == DriverProfile.account_id)
        .join(VehicleType, VehicleType.id == Vehicle.vehicle_type_id)
        .where(
            DriverProfile.online.is_(True),
            DriverProfile.qualification_status == "APPROVED",
            DriverProfile.busy_order_id.is_(None),
            DriverProfile.pending_offer_id.is_(None),
            UserAccount.status == "ACTIVE",
            UserAccount.identity_status == "APPROVED",
            ~UserAccount.phone.like("SIM-%"),
            Vehicle.driver_id == DriverProfile.id,
            Vehicle.enabled.is_(True),
            Vehicle.approval_status == "APPROVED",
            VehicleType.enabled.is_(True),
            DriverLocation.source == "REAL",
            DriverLocation.coord_system == "GCJ02",
            DriverLocation.collected_at.between(now - timedelta(seconds=15), now),
            DriverLocation.received_at.between(now - timedelta(seconds=15), now),
        )
    )
    vehicles = []
    for driver, location, vehicle in rows:
        if driver.id in members or not real_candidate(location, origin, now):
            continue
        # Public nearby markers are approximate; exact position is available only to the matched rider.
        vehicles.append(
            NearbyVehicle(
                id=str(driver.id),
                vehicle_type_id=str(vehicle.vehicle_type_id),
                position=PointDTO(
                    longitude=round(float(location.longitude), 3),
                    latitude=round(float(location.latitude), 3),
                    coord_system="GCJ02",
                ),
            )
        )
        if len(vehicles) == 100:
            break
    return NearbyFleet(
        vehicles=vehicles, radius_m=settings.pickup_radius_m, updated_at=aware(now).isoformat()
    )


class DriverWorkspace(ContractModel):
    experience_scene_id: str | None = None
    scenario_id: str | None
    position: PositionDTO | None
    active_order: OrderDTO | None
    radius_m: int


def workspace(db, user):
    driver = db.scalar(select(DriverProfile).where(DriverProfile.account_id == user.account.id))
    if driver is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "司机档案不存在")
    scene = membership(db, user.account.id)
    loc = db.get(DriverLocation, driver.id)
    position = (
        PositionDTO(
            longitude=float(loc.longitude),
            latitude=float(loc.latitude),
            coord_system=loc.coord_system,
            source=loc.source,
            collected_at=aware(loc.collected_at),
            received_at=aware(loc.received_at),
        )
        if loc
        else None
    )
    order = db.get(RideOrder, driver.busy_order_id) if driver.busy_order_id else None
    experience_scene_id = None
    if settings.app_env == "development" and user.account.id == settings.experience_driver_account_id:
        from app.modules.intelligent.models import RoadNetwork

        experience_scene_id = db.scalar(
            select(CityScenario.id)
            .join(RoadNetwork, RoadNetwork.id == CityScenario.network_id)
            .where(
                RoadNetwork.version_tag == f"paired-{settings.experience_passenger_id}-{user.account.id}"
            )
        )
    return DriverWorkspace(
        experience_scene_id=experience_scene_id,
        scenario_id=scene.id if scene else None,
        position=position,
        active_order=order_dto(db, order) if order else None,
        radius_m=settings.pickup_radius_m,
    )
