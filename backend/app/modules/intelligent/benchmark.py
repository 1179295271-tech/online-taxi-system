"""Reproducible D02 CPU benchmark; does not connect to a database or report model accuracy."""

import json
import platform
import random
from decimal import Decimal
from math import ceil
from time import perf_counter

from .routing import Edge, Node, RouteService
from .schemas import PointDTO


def measure() -> dict:
    rng = random.Random(42)
    nodes = [
        Node(
            str(i), str(i), PointDTO(longitude=117.0 + i * 0.00001, latitude=39.1, coord_system="GCJ02")
        )
        for i in range(1, 1001)
    ]
    pairs = {(i, i % 1000 + 1) for i in range(1, 1001)}
    while len(pairs) < 5000:
        a, b = rng.randrange(1, 1001), rng.randrange(1, 1001)
        if a != b:
            pairs.add((a, b))
    edges = [
        Edge(
            str(i),
            str(a),
            str(b),
            Decimal(rng.randrange(10, 2000)),
            (nodes[a - 1].point, nodes[b - 1].point),
        )
        for i, (a, b) in enumerate(sorted(pairs), 1)
    ]
    graph = RouteService("benchmark-42", nodes, edges, [117, 39, 118, 40])
    timings = []
    for _ in range(100):
        a, b = str(rng.randrange(1, 1001)), str(rng.randrange(1, 1001))
        start = perf_counter()
        graph.shortest_path(graph.version, a, b)
        timings.append((perf_counter() - start) * 1000)
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "seed": 42,
        "nodes": 1000,
        "edges": 5000,
        "queries": 100,
        "p95_ms": round(sorted(timings)[ceil(len(timings) * 0.95) - 1], 3),
        "max_ms": round(max(timings), 3),
        "scope": "loaded graph: Dijkstra, path reconstruction and DTO; excludes DB/HTTP",
    }


if __name__ == "__main__":
    print(json.dumps(measure(), ensure_ascii=False, indent=2))
