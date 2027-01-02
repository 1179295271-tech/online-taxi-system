"""Local paired-account rides. Preview traffic never enters the driver-location table."""

import itertools
from bisect import bisect_left, bisect_right
from datetime import UTC, datetime
from math import atan2, cos, degrees, radians
from random import Random
from uuid import uuid4

from sqlalchemy import select

from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import MapPoint
from app.modules.auth.models import UserAccount
from app.modules.auth.service import utcnow
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.intelligent.models import CityScenario, RoadNetwork
from app.modules.intelligent.routing import ground_distance
from app.modules.intelligent.schemas import PointDTO


def enabled(passenger_id):
    return (
        settings.app_env == "development"
        and settings.experience_driver_account_id
        and passenger_id == settings.experience_passenger_id
    )


def scene_for_driver(db, account_id):
    if (
        settings.app_env != "development"
        or account_id != settings.experience_driver_account_id
        or not settings.experience_passenger_id
    ):
        return None
    return db.scalar(
        select(CityScenario)
        .join(RoadNetwork, RoadNetwork.id == CityScenario.network_id)
        .where(
            RoadNetwork.version_tag == f"paired-{settings.experience_passenger_id}-{account_id}",
            CityScenario.owner_id == settings.experience_passenger_id,
        )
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


@amap.cached(600, list[MapPoint])
def road_lane(center: MapPoint, inbound: bool):
    # Offsets are routing queries only. Every displayed point comes from driving geometry.
    outer = offset(center, -760 if inbound else 640, 320 if inbound else -460)
    start, end = (outer, center) if inbound else (center, outer)
    route = amap.driving(start, end).polyline
    near = []
    for point in reversed(route) if inbound else route:
        if ground_distance(center, point) > 1000:
            break
        if not near or ground_distance(near[-1], point) >= 0.5:
            near.append(point)
    return list(reversed(near)) if inbound else near


def road_traffic(origin, timestamp):
    center = MapPoint(longitude=origin.longitude, latitude=origin.latitude, coord_system="GCJ02")
    cars = []
    for lane in range(2):
        try:
            path = road_lane(center, inbound=lane == 0)
        except BusinessError:
            continue
        distances = [0.0]
        for first, last in itertools.pairwise(path):
            distances.append(distances[-1] + ground_distance(first, last))
        length = distances[-1]
        if length < 60:
            continue
        speed = 5.0 + lane
        capacity = max(1, min(5, int(length / 75)))
        for slot in range(capacity):
            passage, distance = divmod(timestamp * speed + length * (slot + 0.5) / capacity, length)
            car_id = f"traffic-{lane}-{slot}-{int(passage)}"
            # Keep one stream on each usable road. Sample other arrivals once per traversal,
            # so polling, refreshing and quoting all see the same cars between endpoints.
            if slot and Random(f"{origin.longitude:.5f},{origin.latitude:.5f}/{car_id}").random() < 0.5:
                continue
            motion = road_window(path, distances, distance, speed)
            cars.append(
                {
                    "id": car_id,
                    "name": "附近车辆",
                    "position": motion[0]["position"],
                    "heading": motion[0]["heading"],
                    "motion": motion,
                    "paired": False,
                    "vehicle_type_id": None,
                }
            )
    return cars


def road_window(path, distances, start, speed):
    # Include every corner before the next poll, so the browser never cuts across a block.
    end = min(start + speed * 7, distances[-1])
    first = bisect_right(distances, start)
    last = bisect_left(distances, end)
    motion = []
    for distance in [start, *distances[first:last], end]:
        i = min(bisect_right(distances, distance), len(path) - 1)
        a, b = path[i - 1], path[i]
        fraction = (distance - distances[i - 1]) / (distances[i] - distances[i - 1])
        dx = (b.longitude - a.longitude) * cos(radians(a.latitude))
        dy = b.latitude - a.latitude
        motion.append(
            {
                "elapsed_s": (distance - start) / speed,
                "position": MapPoint(
                    longitude=a.longitude + fraction * (b.longitude - a.longitude),
                    latitude=a.latitude + fraction * dy,
                    coord_system="GCJ02",
                ),
                "heading": degrees(atan2(dx, dy)) % 360,
            }
        )
    return motion


def preview(db, origin, timestamp):
    _, vehicle, _ = vehicle_for_pair(db)
    cars = road_traffic(origin, timestamp)
    if cars:
        closest = min(cars, key=lambda car: ground_distance(origin, car["position"]))
        closest.update(paired=True, vehicle_type_id=str(vehicle.vehicle_type_id))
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


def position_order(db, row, origin, road_position):
    """Freeze the same preview point at booking and bind again for a later reservation."""
    row.config_json = dict(row.config_json, center=origin.model_dump(), driver_pickup=road_position)
    for member in row.fleet_json:
        if member["account_id"] != row.config_json["paired_driver_account"]:
            continue
        driver = db.get(DriverProfile, member["driver_id"], with_for_update=True)
        if not driver.busy_order_id and not driver.pending_offer_id:
            loc = db.get(DriverLocation, driver.id)
            if loc and loc.source == "SIMULATED":
                point = PointDTO.model_validate(road_position)
                loc.longitude, loc.latitude = point.longitude, point.latitude
                loc.collected_at = loc.received_at = utcnow()
