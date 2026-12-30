"""Independent Floyd-Warshall reference, snapping and append-only import checks."""

import copy
import json
import random
from decimal import Decimal

import pytest
from pydantic import ValidationError
from sqlalchemy import func, select

from app.core.config import settings
from app.core.http import BusinessError
from app.db.session import SessionLocal
from app.modules.intelligent.models import RoadEdge, RoadNetwork, RoadNode
from app.modules.intelligent.network_import import DATA, NetworkFile, import_network
from app.modules.intelligent.routing import Edge, Node, RouteService, ground_distance
from app.modules.intelligent.schemas import PlaceDTO, PointDTO


def point(i=0):
    return PointDTO(longitude=117.1 + i * 0.0001, latitude=39.1, coord_system="GCJ02")


def graph():
    nodes = [Node(str(i), str(i), point(i)) for i in range(1, 13)]
    edges = []
    rng = random.Random(42)
    # Eight strongly connected nodes, a one-way pair and two isolated nodes.
    for i in range(1, 9):
        for j in range(1, 9):
            if i != j:
                edges.append(
                    Edge(
                        str(len(edges) + 1),
                        str(i),
                        str(j),
                        Decimal(rng.randrange(1, 500)),
                        (point(i), point(j)),
                    )
                )
    edges.append(Edge("100", "9", "10", Decimal(20), (point(9), point(10))))
    return RouteService("test-v1", nodes, edges, [117, 39, 118, 40])


def test_all_pairs_against_independent_floyd_warshall():
    service = graph()
    inf = Decimal("Infinity")
    reference = {(i, j): Decimal(0) if i == j else inf for i in service.nodes for j in service.nodes}
    for edge in service.edges.values():
        reference[edge.source, edge.target] = min(reference[edge.source, edge.target], edge.length_m)
    for k in service.nodes:
        for i in service.nodes:
            for j in service.nodes:
                reference[i, j] = min(reference[i, j], reference[i, k] + reference[k, j])
    reached = unreachable = 0
    for (source, target), expected in reference.items():
        if expected.is_infinite():
            with pytest.raises(BusinessError) as exc:
                service.shortest_path(service.version, source, target)
            assert exc.value.code == "ROUTE_UNREACHABLE"
            unreachable += 1
            continue
        route = service.shortest_path(service.version, source, target)
        assert Decimal(str(route.distance_m)) == expected
        cursor = source
        length = Decimal(0)
        for edge_id in route.edge_ids:
            edge = service.edges[edge_id]
            assert cursor == edge.source
            cursor = edge.target
            length += edge.length_m
        assert cursor == target and length == expected
        assert route.polyline[0] == service.nodes[source].point
        assert route.polyline[-1] == service.nodes[target].point
        reached += 1
    assert reached >= 30 and unreachable >= 5


def test_parallel_equal_edges_stable_tie_break_and_single_source():
    nodes = [Node(str(i), str(i), point(i)) for i in range(1, 5)]
    specs = [(1, 2, 8), (1, 2, 2), (1, 3, 2), (2, 4, 2), (3, 4, 2)]
    edges = [
        Edge(str(i), str(a), str(b), Decimal(w), (point(a), point(b)))
        for i, (a, b, w) in enumerate(specs, 1)
    ]
    service = RouteService("tie", nodes, list(reversed(edges)), [117, 39, 118, 40])
    for _ in range(5):
        route = service.shortest_path("tie", "1", "4")
        assert route.edge_ids == ["2", "4"] and route.distance_m == 4
    distances, _ = service.tree_from("1")
    assert distances["4"] == 4
    same = service.shortest_path("tie", "1", "1")
    assert same.distance_m == 0 and same.edge_ids == [] and len(same.polyline) == 1
    with pytest.raises(BusinessError):
        service.shortest_path("wrong", "1", "4")


def test_snap_uses_metres_and_checks_explicit_node_and_coordinate_system():
    service = graph()
    near = PlaceDTO(name="用户选点", **point(1).model_dump())
    assert service.match_node(service.version, near).node_id == "1"
    assert ground_distance(point(1), point(2)) < 10
    for patch, code in [
        ({"coord_system": "WGS84"}, "INVALID_COORDINATE"),
        ({"longitude": 120.0}, "INVALID_COORDINATE"),
        ({"longitude": 117.9}, "NODE_NOT_MATCHED"),
        ({"node_id": "999"}, "NODE_NOT_MATCHED"),
    ]:
        with pytest.raises(BusinessError) as exc:
            service.match_node(service.version, near.model_copy(update=patch))
        assert exc.value.code == code
    denied = RouteService("no-pickup", [Node("1", "道路点", point(1), False)], [], [117, 39, 118, 40])
    with pytest.raises(BusinessError):
        denied.match_node(denied.version, near)


@pytest.mark.parametrize("change", ["length", "endpoint", "duplicate", "geometry", "coord", "bounds"])
def test_import_rejects_invalid_topology(change):
    data = json.loads(DATA.read_text("utf8"))
    if change == "length":
        data["edges"][0]["length_m"] = "-1"
    elif change == "endpoint":
        data["edges"][0]["target"] = "unknown"
    elif change == "duplicate":
        data["nodes"].append(copy.deepcopy(data["nodes"][0]))
    elif change == "geometry":
        data["edges"][0]["geometry"].reverse()
    elif change == "coord":
        data["edges"][0]["geometry"][0]["coord_system"] = "WGS84"
    else:
        data["bounds"] = [1, 2, 3, 4]
    with pytest.raises(ValidationError):
        NetworkFile.model_validate(data)


def test_import_repeat_is_immutable_and_disabled_edges_ignored(tmp_path, monkeypatch):
    with SessionLocal() as db:
        network = import_network(db, DATA, enable=True)
        before = (db.scalar(select(func.count(RoadNode.id))), db.scalar(select(func.count(RoadEdge.id))))
        assert import_network(db, DATA, enable=True).id == network.id
        assert before == (
            db.scalar(select(func.count(RoadNode.id))),
            db.scalar(select(func.count(RoadEdge.id))),
        )
        loaded, service = RouteService.load(db, network.version_tag)
        assert len(service.edges) == len(json.loads(DATA.read_text("utf8"))["edges"]) - 1
        assert loaded.license_note and loaded.region_json["synthetic"]
        data = json.loads(DATA.read_text("utf8"))
        data["edges"][0]["length_m"] = "999"
        changed = tmp_path / "changed.json"
        changed.write_text(json.dumps(data), "utf8")
        with pytest.raises(ValueError, match="immutable"):
            import_network(db, changed)
        monkeypatch.setattr(settings, "app_env", "production")
        with pytest.raises(ValueError, match="Synthetic"):
            import_network(db, DATA)
        assert db.scalar(select(func.count(RoadNetwork.id))) == 1
