"""Provider road quotes for regular bookings, independent of simulator graphs."""

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import MapPoint
from app.modules.auth.models import UserAccount
from app.modules.intelligent import experience_fleet
from app.modules.intelligent.models import RoadNetwork, RoadNode
from app.modules.intelligent.routing import ground_distance

from .quote import create_quote

VERSION = "amap-driving-v1"


def driving_quote(db, account_id, command):
    for place in (command.origin, command.destination):
        if place.coord_system != "GCJ02" or not (
            73 < place.longitude < 136 and 18 < place.latitude < 54
        ):
            raise BusinessError(422, "INVALID_COORDINATE", "请选择中国境内GCJ02地址")
    # No account/network locks are held during provider I/O.
    db.commit()
    driving = amap.driving(
        MapPoint(**command.origin.model_dump(exclude={"name", "node_id"})),
        MapPoint(**command.destination.model_dump(exclude={"name", "node_id"})),
    )
    paired = bool(experience_fleet.enabled(account_id))
    driver_pickup = None
    if paired:
        cars = experience_fleet.road_traffic(command.origin, datetime.now(UTC).timestamp())
        if cars:
            driver_pickup = min(cars, key=lambda car: ground_distance(command.origin, car["position"]))[
                "position"
            ]
    version = f"paired-{account_id}-{settings.experience_driver_account_id}" if paired else VERSION
    network = db.scalar(select(RoadNetwork).where(RoadNetwork.version_tag == version))
    if network is None:
        try:
            with db.begin_nested():
                network = RoadNetwork(
                    version_tag=version,
                    source_name="高德Web服务驾车规划（非自主路网）",
                    license_note="使用须遵守高德开放平台服务条款；不作为可导出的道路数据库",
                    coord_system="GCJ02",
                    enabled=True,
                    region_json={"bounds": [73, 18, 136, 54], "synthetic": paired, "provider": "AMAP"},
                )
                db.add(network)
                db.flush()
        except IntegrityError:
            network = db.scalar(select(RoadNetwork).where(RoadNetwork.version_tag == version))
    if not network.enabled:
        raise BusinessError(503, "ROUTE_UNAVAILABLE", "高德道路报价暂未启用")
    account = db.get(UserAccount, account_id, populate_existing=True, with_for_update=True)
    if account is None or account.role != "PASSENGER" or account.status != "ACTIVE":
        raise BusinessError(403, "FORBIDDEN", "当前账户不可下单")
    if paired:
        _, vehicle, _ = experience_fleet.vehicle_for_pair(db)
        if str(vehicle.vehicle_type_id) != command.vehicle_type_id:
            raise BusinessError(422, "DRIVER_INELIGIBLE", "请选择体验司机已审核车辆的车型")
        experience_fleet.ensure_scene(db, network, account, vehicle, command.origin)
    # These nodes identify frozen endpoints only. No straight-line edges are fabricated.
    for field in ("origin", "destination"):
        place = getattr(command, field)
        row = db.scalar(
            select(RoadNode)
            .where(
                RoadNode.network_id == network.id,
                RoadNode.longitude == Decimal(str(place.longitude)).quantize(Decimal("0.0000001")),
                RoadNode.latitude == Decimal(str(place.latitude)).quantize(Decimal("0.0000001")),
            )
            .limit(1)
        )
        if row is None:
            row = RoadNode(
                network_id=network.id,
                node_code=uuid4().hex,
                name=place.name,
                longitude=Decimal(str(place.longitude)),
                latitude=Decimal(str(place.latitude)),
                pickup_allowed=True,
            )
            db.add(row)
            db.flush()
        command = command.model_copy(update={field: place.model_copy(update={"node_id": str(row.id)})})
    return create_quote(
        db, account_id, command, network_version=version, driving=driving, driver_pickup=driver_pickup
    )
