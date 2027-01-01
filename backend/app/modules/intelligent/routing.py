"""D02 immutable directed graph; Dijkstra never calls an external map provider."""

from dataclasses import dataclass
from decimal import Decimal
from heapq import heappop, heappush
from math import asin, cos, radians, sin, sqrt

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.http import BusinessError

from .models import CityScenario, RoadEdge, RoadNetwork, RoadNode
from .schemas import PlaceDTO, PointDTO, RouteDTO, RouteSource


def ground_distance(a: PointDTO, b: PointDTO) -> float:
    """Metres on the sphere, for snapping only; never substitutes for road length."""
    lat1, lat2 = radians(a.latitude), radians(b.latitude)
    dlat, dlon = lat2 - lat1, radians(b.longitude - a.longitude)
    value = sin(dlat / 2) ** 2 + cos(lat1) * cos(lat2) * sin(dlon / 2) ** 2
    return 6371008.8 * 2 * asin(sqrt(min(1, value)))


@dataclass(frozen=True)
class Node:
    id: str
    name: str
    point: PointDTO
    pickup_allowed: bool = True


@dataclass(frozen=True)
class Edge:
    id: str
    source: str
    target: str
    length_m: Decimal
    geometry: tuple[PointDTO, ...]


class RouteService:
    """One loaded version per instance. Reusable single-source trees for D09."""

    def __init__(self, version: str, nodes: list[Node], edges: list[Edge], bounds: list[float]):
        self.version = version
        self.nodes = {n.id: n for n in nodes}
        self.edges = {e.id: e for e in edges}
        self.bounds = bounds
        self.adjacency: dict[str, list[Edge]] = {key: [] for key in self.nodes}
        for edge in edges:
            if edge.source not in self.nodes or edge.target not in self.nodes:
                raise ValueError("Road edge references an unknown node")
            if not edge.length_m.is_finite() or edge.length_m <= 0:
                raise ValueError("Road length must be finite and positive")
            self.adjacency[edge.source].append(edge)
        for items in self.adjacency.values():
            items.sort(key=lambda e: int(e.id))

    @classmethod
    def load(cls, db: Session, version: str | None = None) -> tuple[RoadNetwork, "RouteService"]:
        query = select(RoadNetwork).filter_by(enabled=True)
        if version is not None:
            query = query.filter_by(version_tag=version)
        else:
            query = query.where(~RoadNetwork.id.in_(select(CityScenario.network_id)))
            # Provider endpoint registries are not a routable graph.
            query = query.where(RoadNetwork.version_tag != "amap-driving-v1")
        network = db.scalar(query.order_by(RoadNetwork.id.desc()).limit(1))
        if network is None:
            raise BusinessError(503, "ROUTE_UNAVAILABLE", "暂无可用路网，请稍后重试")
        nodes = [
            Node(
                str(n.id),
                n.name,
                PointDTO(
                    longitude=float(n.longitude),
                    latitude=float(n.latitude),
                    coord_system=network.coord_system,
                ),
                n.pickup_allowed,
            )
            for n in db.scalars(select(RoadNode).filter_by(network_id=network.id))
        ]
        edges = [
            Edge(
                str(e.id),
                str(e.from_node_id),
                str(e.to_node_id),
                e.length_m,
                tuple(PointDTO(**p) for p in e.geometry_json),
            )
            for e in db.scalars(select(RoadEdge).filter_by(network_id=network.id, enabled=True))
        ]
        if not nodes:
            raise BusinessError(503, "ROUTE_UNAVAILABLE", "路网尚无有效节点")
        try:
            return network, cls(network.version_tag, nodes, edges, network.region_json["bounds"])
        except (KeyError, ValueError) as exc:
            raise BusinessError(503, "ROUTE_UNAVAILABLE", "路网数据不可用") from exc

    def _version(self, version: str) -> None:
        if version != self.version:
            raise BusinessError(503, "ROUTE_UNAVAILABLE", "请求的路网版本不可用")

    def match_node(self, network_version: str, place: PlaceDTO) -> PlaceDTO:
        self._version(network_version)
        coord = next(iter(self.nodes.values())).point.coord_system
        if place.coord_system != coord:
            raise BusinessError(422, "INVALID_COORDINATE", "请先统一地点和路网的坐标系")
        west, south, east, north = self.bounds
        if not (west <= place.longitude <= east and south <= place.latitude <= north):
            raise BusinessError(422, "INVALID_COORDINATE", "地点超出当前服务区域，请重新选点")
        candidates = [n for n in self.nodes.values() if n.pickup_allowed]
        if place.node_id is not None:
            candidates = [n for n in candidates if n.id == place.node_id]
        ranked = sorted((ground_distance(place, n.point), int(n.id), n) for n in candidates)
        if not ranked or ranked[0][0] > 80:
            raise BusinessError(422, "NODE_NOT_MATCHED", "80米内没有可用上下车点，请重新选择")
        node = ranked[0][2]
        return PlaceDTO(name=node.name, node_id=node.id, **node.point.model_dump())

    def tree_from(self, source: str) -> tuple[dict[str, Decimal], dict[str, Edge]]:
        if source not in self.nodes:
            raise BusinessError(422, "NODE_NOT_MATCHED", "起点不属于当前路网")
        distances = {source: Decimal(0)}
        previous: dict[str, Edge] = {}
        heap = [(Decimal(0), source)]
        while heap:
            distance, node = heappop(heap)
            if distance != distances[node]:
                continue
            for edge in self.adjacency[node]:
                candidate = distance + edge.length_m
                if edge.target not in distances or candidate < distances[edge.target]:
                    distances[edge.target] = candidate
                    previous[edge.target] = edge
                    heappush(heap, (candidate, edge.target))
        return distances, previous

    def shortest_path(self, network_version: str, from_node_id: str, to_node_id: str) -> RouteDTO:
        self._version(network_version)
        if to_node_id not in self.nodes:
            raise BusinessError(422, "NODE_NOT_MATCHED", "终点不属于当前路网")
        return self.route_from_tree(from_node_id, to_node_id, self.tree_from(from_node_id))

    def route_from_tree(
        self,
        from_node_id: str,
        to_node_id: str,
        tree: tuple[dict[str, Decimal], dict[str, Edge]],
    ) -> RouteDTO:
        """Reconstruct a route without another search on this immutable graph."""
        distances, previous = tree
        if to_node_id not in distances:
            raise BusinessError(422, "ROUTE_UNREACHABLE", "当前路网无法到达终点，请重新选点")
        path: list[Edge] = []
        cursor = to_node_id
        while cursor != from_node_id:
            edge = previous[cursor]
            path.append(edge)
            cursor = edge.source
        path.reverse()
        points = [self.nodes[from_node_id].point]
        for edge in path:
            for point in edge.geometry:
                if point != points[-1]:
                    points.append(point)
        return RouteDTO(
            source=RouteSource.SELF_DIJKSTRA,
            network_version=self.version,
            from_node_id=from_node_id,
            to_node_id=to_node_id,
            edge_ids=[e.id for e in path],
            polyline=points,
            distance_m=float(distances[to_node_id]),
        )
