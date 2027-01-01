"""Bounded provider pickup costs. No SQL transaction stays open during network I/O."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.amap import service as amap
from app.integrations.amap.schemas import MapPoint
from app.modules.intelligent.routing import ground_distance
from app.modules.intelligent.schemas import EtaDTO, RouteDTO


def pickup_pairs(orders, drivers, networks, excluded):
    jobs = []
    # Fair round-robin budget across orders: at most 24 requests per worker cycle.
    choices = []
    for order in orders:
        network = networks.get(order.network)
        if network is None or not network.provider:
            continue
        target = network.graph.nodes[order.target].point
        eligible = [
            d
            for d in drivers
            if (order.order_id, d.driver_id) not in excluded
            and d.source == "REAL"
            and ground_distance(d.position, target) <= settings.pickup_radius_m
        ]
        eligible.sort(key=lambda d: (ground_distance(d.position, target), d.driver_id))
        choices.append([(order, d, target) for d in eligible[:6]])
    for rank in range(6):
        for items in choices:
            if len(items) > rank and len(jobs) < 24:
                jobs.append(items[rank])

    def calculate(job):
        order, driver, target = job
        try:
            driving = amap.driving(
                MapPoint(**driver.position.model_dump(exclude={"name", "node_id"})),
                MapPoint(**target.model_dump()),
            )
        except BusinessError:
            return None
        route = RouteDTO(
            source="AMAP",
            network_version=order.network,
            from_node_id=None,
            to_node_id=order.target,
            edge_ids=[],
            polyline=driving.polyline,
            distance_m=driving.distance_m,
        )
        eta = EtaDTO(
            segment_type="PICKUP",
            duration_s=driving.duration_s,
            estimated_arrival_at=datetime.now(UTC) + timedelta(seconds=driving.duration_s),
            method="AMAP",
            model_version=None,
            updated_at=driving.updated_at,
        )
        return (order.order_id, driver.driver_id), (route, eta)

    with ThreadPoolExecutor(max_workers=8) as pool:
        return dict(item for item in pool.map(calculate, jobs) if item is not None)
