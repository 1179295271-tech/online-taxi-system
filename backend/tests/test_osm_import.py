from copy import deepcopy
from decimal import Decimal

import pytest

from app.core.http import BusinessError
from app.modules.intelligent.osm_import import convert_osm
from app.modules.intelligent.routing import Edge, Node, RouteService
from app.modules.intelligent.schemas import PointDTO


def extract():
    return {
        "elements": [
            {"type": "node", "id": 1, "lon": 117.1, "lat": 39.1},
            {"type": "node", "id": 2, "lon": 117.101, "lat": 39.101},
            {"type": "node", "id": 3, "lon": 117.102, "lat": 39.1},
            {
                "type": "way",
                "id": 50,
                "nodes": [1, 2, 3],
                "tags": {"highway": "residential", "oneway": "yes"},
            },
            {"type": "way", "id": 51, "nodes": [1, 3], "tags": {"highway": "footway"}},
        ]
    }


def test_directed_real_geometry_routes_around_bend_and_not_through_footway():
    network = convert_osm(extract(), "osm-test")
    graph = RouteService(
        network.version,
        [
            Node(
                n.code,
                n.name,
                PointDTO(longitude=n.longitude, latitude=n.latitude, coord_system=network.coord_system),
            )
            for n in network.nodes
        ],
        [
            Edge(str(i + 1), e.source, e.target, Decimal(e.length_m), tuple(e.geometry))
            for i, e in enumerate(network.edges)
        ],
        list(network.bounds),
    )
    route = graph.shortest_path("osm-test", "1", "3")
    assert len(route.polyline) == 3 and route.polyline[1].latitude == 39.101
    assert route.distance_m > 200 and not network.synthetic and network.historical is None
    with pytest.raises(BusinessError, match="无法到达"):
        graph.shortest_path("osm-test", "3", "1")


@pytest.mark.parametrize("change", ["restriction", "conditional", "missing", "barrier", "speed"])
def test_unsupported_rules_and_incomplete_extract_fail_closed(change):
    data = deepcopy(extract())
    if change == "restriction":
        data["elements"].append(
            {
                "type": "relation",
                "tags": {"type": "restriction", "restriction": "no_left_turn"},
                "members": [{"ref": 50, "type": "way", "role": "from"}],
            }
        )
    elif change == "conditional":
        data["elements"][3]["tags"]["access:conditional"] = "no @ (08:00-09:00)"
    elif change == "missing":
        data["elements"].pop(0)
    elif change == "barrier":
        data["elements"][0]["tags"] = {"barrier": "gate"}
    else:
        data["elements"][3]["tags"]["maxspeed"] = "30 mph"
    with pytest.raises(ValueError):
        convert_osm(data, "invalid")


def test_reverse_oneway_coordinate_conversion_and_grade_separation():
    data = extract()
    data["elements"][3]["tags"]["oneway"] = "-1"
    # Same coordinates on different OSM IDs never create a junction.
    data["elements"] += [
        {"type": "node", "id": 9, "lon": 117.101, "lat": 39.101},
        {"type": "node", "id": 10, "lon": 117.101, "lat": 39.102},
        {"type": "way", "id": 52, "nodes": [9, 10], "tags": {"highway": "primary", "bridge": "yes"}},
    ]
    network = convert_osm(
        data,
        "converted",
        transform=lambda p: p.model_copy(
            update={"longitude": p.longitude + 0.006, "coord_system": "GCJ02"}
        ),
    )
    assert network.nodes[0].longitude == pytest.approx(117.106)
    assert (network.edges[0].source, network.edges[0].target) == ("2", "1")
    assert not any(e.source == "2" and e.target == "9" for e in network.edges)
