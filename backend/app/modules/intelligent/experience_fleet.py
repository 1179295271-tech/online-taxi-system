"""Local paired-account rides. Preview traffic never enters the driver-location table."""

from datetime import UTC, datetime
from math import cos, radians, sin
from uuid import uuid4

from sqlalchemy import select

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.auth.models import UserAccount
from app.modules.auth.service import utcnow
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.intelligent.models import CityScenario
from app.modules.intelligent.schemas import PointDTO


def enabled(passenger_id):
    return (
        settings.app_env == "development"
        and settings.experience_driver_account_id
        and passenger_id == settings.experience_passenger_id
    )


def vehicle_for_pair(db):
    row = db.execute(
        select(DriverProfile, Vehicle, UserAccount)
        .join(Vehicle, Vehicle.driver_id == DriverProfile.id)
        .join(UserAccount, UserAccount.id == DriverProfile.account_id)
        .where(
            UserAccount.id == settings.experience_driver_account_id,
            UserAccount.role == "DRIVER",
            UserAccount.status == "ACTIVE",
            DriverProfile.qualification_status == "APPROVED",
            Vehicle.approval_status == "APPROVED",
            Vehicle.enabled.is_(True),
        )
        .order_by((Vehicle.id == DriverProfile.active_vehicle_id).desc(), Vehicle.id)
    ).first()
    if not row:
        raise BusinessError(409, "DRIVER_INELIGIBLE", "体验司机暂无可用的已审核车辆")
    return row


def offset(origin, east, north):
    return PointDTO(
        longitude=round(origin.longitude + east / (111320 * cos(radians(origin.latitude))), 7),
        latitude=round(origin.latitude + north / 111320, 7),
        coord_system="GCJ02",
    )


def pickup_position(origin):
    return offset(origin, 38, 32)


def preview(db, origin, timestamp):
    driver, vehicle, account = vehicle_for_pair(db)
    cars = [
        {
            "id": str(driver.id),
            "name": account.display_name,
            "position": pickup_position(origin),
            "heading": 132,
            "paired": True,
            "vehicle_type_id": str(vehicle.vehicle_type_id),
        }
    ]
    for i, (east, north, angle) in enumerate(
        [(-240, 115, 25), (260, 160, 75), (-350, -200, 80), (190, -235, 160), (470, -60, 25)]
    ):
        phase = timestamp / 16 + i
        dx, dy = sin(radians(angle)), cos(radians(angle))
        shift = 65 * sin(phase)
        cars.append(
            {
                "id": f"traffic-{i}",
                "name": "演示车辆",
                "paired": False,
                "vehicle_type_id": None,
                "position": offset(origin, east + dx * shift, north + dy * shift),
                "heading": (angle + (180 if cos(phase) < 0 else 0)) % 360,
            }
        )
    return cars


def ensure_scene(db, network, passenger, vehicle, origin):
    row = db.scalar(select(CityScenario).where(CityScenario.network_id == network.id))
    if row is None:
        row = CityScenario(
            id=uuid4().hex,
            owner_id=passenger.id,
            network_id=network.id,
            config_json={
                "city": "本机体验车队",
                "center": origin.model_dump(include={"longitude", "latitude", "coord_system"}),
                "mode": "HALL",
                "tick": 0,
                "last_tick": datetime.now(UTC).timestamp(),
                "automatic": False,
                "vehicle_type_id": str(vehicle.vehicle_type_id),
                "paired_driver_account": settings.experience_driver_account_id,
            },
            fleet_json=[],
            trace_json=[],
            created_at=utcnow(),
        )
        db.add(row)
        db.flush()


def position_order(db, row, origin):
    """Freeze the same preview point at booking and bind again for a later reservation."""
    row.config_json = dict(row.config_json, center=origin.model_dump())
    for member in row.fleet_json:
        if member["account_id"] != row.config_json["paired_driver_account"]:
            continue
        driver = db.get(DriverProfile, member["driver_id"], with_for_update=True)
        if not driver.busy_order_id and not driver.pending_offer_id:
            loc = db.get(DriverLocation, driver.id)
            if loc and loc.source == "SIMULATED":
                point = pickup_position(origin)
                loc.longitude, loc.latitude = point.longitude, point.latitude
                loc.collected_at = loc.received_at = utcnow()
