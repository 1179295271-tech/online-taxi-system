"""Convert a local OSM/Overpass JSON extract to the validated network format.

No data downloads. Unsupported turn/conditional rules fail closed. Speed defaults
are planning assumptions only, never historical observations or billing evidence.
"""

import argparse
import json
from decimal import Decimal
from itertools import pairwise
from pathlib import Path

from .network_import import ImportEdge, ImportNode, NetworkFile
from .routing import ground_distance
from .schemas import PointDTO

SPEEDS = {
    "motorway": 80,
    "motorway_link": 40,
    "trunk": 60,
    "trunk_link": 40,
    "primary": 50,
    "primary_link": 30,
    "secondary": 40,
    "secondary_link": 30,
    "tertiary": 30,
    "tertiary_link": 30,
    "unclassified": 30,
    "residential": 30,
    "living_street": 10,
    "service": 15,
}
ALLOWED = {"yes", "permissive", "designated"}


def accessible(tags):
    if tags.get("highway") not in SPEEDS or tags.get("area") == "yes":
        return False
    for key in ("motorcar", "motor_vehicle", "vehicle", "access"):
        if key in tags:
            return tags[key] in ALLOWED
    return True


def convert_osm(data, version, *, transform=None):
    """Return a research network. Node IDs preserve overpass/bridge topology.

    transform accepts WGS84 PointDTO and returns GCJ02 PointDTO; use the official
    backend provider converter when --gcj02 is selected, never relabel coordinates.
    """
    elements = data.get("elements", [])
    raw_nodes = {str(e["id"]): e for e in elements if e.get("type") == "node"}
    ways = [e for e in elements if e.get("type") == "way" and accessible(e.get("tags", {}))]
    if not ways:
        raise ValueError("No motorcar roads in extract; export ways plus all referenced nodes")
    way_ids = {str(w["id"]) for w in ways}
    for relation in elements:
        tags = relation.get("tags", {})
        if (
            relation.get("type") == "relation"
            and tags.get("type") == "restriction"
            and any(str(m.get("ref")) in way_ids for m in relation.get("members", []))
        ):
            raise ValueError(
                "Turn restrictions require an edge-state routing graph; extract cannot be enabled"
            )
    points, names, edges = {}, {}, []
    no_pickup = {
        str(ref)
        for way in ways
        if way.get("tags", {}).get("highway") in {"motorway", "motorway_link", "trunk", "trunk_link"}
        for ref in way["nodes"]
    }
    for way in ways:
        tags = way.get("tags", {})
        unsupported = (":conditional", ":forward", ":backward")
        if any(k.endswith(unsupported) for k in tags) or any(
            k in tags
            for k in ("restriction", "maxheight", "maxwidth", "maxweight", "maxaxleload", "reversible")
        ):
            raise ValueError(f"Unsupported motorcar rules in way {way['id']}; review extract first")
        direction = tags.get(
            "oneway",
            "yes" if tags.get("junction") == "roundabout" or tags["highway"] == "motorway" else "no",
        )
        if direction not in {"yes", "1", "true", "-1", "no", "0", "false"}:
            raise ValueError(f"Unsupported oneway value in way {way['id']}")
        speed = tags.get("maxspeed")
        if speed is None:
            speed = SPEEDS[tags["highway"]]
        else:
            try:
                speed = Decimal(speed)
                if not 0 < speed <= 200:
                    raise ValueError
            except (ArithmeticError, ValueError):
                raise ValueError(
                    f"Non-numeric km/h speed in way {way['id']}; review instead of guessing"
                ) from None
        refs = [str(n) for n in way.get("nodes", [])]
        if len(refs) < 2 or any(n not in raw_nodes for n in refs):
            raise ValueError(
                f"Incomplete nodes in way {way['id']}; export out body and referenced nodes"
            )
        for ref in refs:
            node = raw_nodes[ref]
            ntags = node.get("tags", {})
            if (
                "barrier" in ntags
                or any(k.endswith(":conditional") for k in ntags)
                or not all(
                    ntags.get(k, "yes") in ALLOWED
                    for k in ("motorcar", "motor_vehicle", "vehicle", "access")
                )
            ):
                raise ValueError(f"Barrier or access rule at node {ref}; routing needs manual review")
            if ref not in points:
                point = PointDTO(
                    longitude=float(node["lon"]), latitude=float(node["lat"]), coord_system="WGS84"
                )
                points[ref] = transform(point) if transform else point
                if points[ref].coord_system != ("GCJ02" if transform else "WGS84"):
                    raise ValueError("Coordinate converter returned wrong coordinate system")
                names[ref] = (ntags.get("name") or tags.get("name") or f"OSM节点{ref}")[:100]
        for left, right in pairwise(refs):
            a, b = points[left], points[right]
            length = Decimal(str(ground_distance(a, b))).quantize(Decimal("0.001"))
            if left == right or length <= 0:
                continue
            directions = [(right, left)] if direction == "-1" else [(left, right)]
            if direction in {"no", "0", "false"}:
                directions.append((right, left))
            for source, target in directions:
                edges.append(
                    ImportEdge(
                        source=source,
                        target=target,
                        length_m=length,
                        speed_limit_kmh=Decimal(str(speed)),
                        signal_count=int(
                            raw_nodes[target].get("tags", {}).get("highway") == "traffic_signals"
                        ),
                        geometry=[points[source], points[target]],
                    )
                )
    if not edges:
        raise ValueError("No positive-length motorcar edges")
    lngs, lats = [p.longitude for p in points.values()], [p.latitude for p in points.values()]
    return NetworkFile(
        version=version,
        source_name="OpenStreetMap本地提取；待实地核验",
        license_note="© OpenStreetMap contributors, ODbL 1.0; https://www.openstreetmap.org/copyright ; "
        "仅研究使用；默认限速为规划假设，不代表实测速度。需核对提取范围的完整性、许可和交通规则。",
        synthetic=False,
        coord_system="GCJ02" if transform else "WGS84",
        bounds=(min(lngs) - 0.000001, min(lats) - 0.000001, max(lngs) + 0.000001, max(lats) + 0.000001),
        nodes=[
            ImportNode(
                code=k,
                name=names[k],
                longitude=p.longitude,
                latitude=p.latitude,
                pickup_allowed=k not in no_pickup,
            )
            for k, p in points.items()
        ],
        edges=edges,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--version", required=True)
    parser.add_argument(
        "--gcj02",
        action="store_true",
        help="Convert each unique node using configured AMap service; uses API quota",
    )
    args = parser.parse_args()
    transform = None
    if args.gcj02:
        from app.integrations.amap.service import convert

        transform = convert
    result = convert_osm(json.loads(args.input.read_text("utf8")), args.version, transform=transform)
    if args.output.exists():
        raise ValueError("Output exists; select a new version/path")
    args.output.write_text(result.model_dump_json(indent=2), encoding="utf8")
    print(
        f"Converted {len(result.nodes)} nodes / {len(result.edges)} directed edges; historical ETA remains unavailable until genuine observations are supplied"
    )


if __name__ == "__main__":
    main()
