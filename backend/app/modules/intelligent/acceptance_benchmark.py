"""D90: standalone synthetic scale measurement; never writes to the application DB."""

import argparse
import json
import platform
import random
import subprocess
from decimal import Decimal
from pathlib import Path
from time import perf_counter

from .dispatch_benchmark import measure
from .experiment_evaluation import distribution
from .features import digest
from .routing import Edge, Node, RouteService
from .schemas import PointDTO


def scale_graph(nodes: int = 1000, edges: int = 5000, seed: int = 42) -> RouteService:
    if not 2 <= nodes <= 1000 or not nodes <= edges <= 5000:
        raise ValueError("Expected 2..1000 nodes, nodes..5000 edges")
    rng = random.Random(seed)
    points = [
        PointDTO(
            longitude=117.1 + (i % 40) * 0.0001, latitude=39.1 + (i // 40) * 0.0001, coord_system="GCJ02"
        )
        for i in range(nodes)
    ]
    vertices = [Node(str(i + 1), f"synthetic-{i + 1}", p) for i, p in enumerate(points)]
    specs = [(i, (i + 1) % nodes) for i in range(nodes)]
    # The directed ring guarantees connectivity; other edges may be parallel.
    while len(specs) < edges:
        a, b = rng.randrange(nodes), rng.randrange(nodes)
        if a != b:
            specs.append((a, b))
    links = [
        Edge(
            str(i + 1), str(a + 1), str(b + 1), Decimal(rng.randrange(50, 2001)), (points[a], points[b])
        )
        for i, (a, b) in enumerate(specs)
    ]
    return RouteService("d90-synthetic-scale-v1", vertices, links, [117, 39, 118, 40])


def reference(graph: RouteService, source: str) -> dict[str, Decimal]:
    """Bellman-Ford: independent relaxation, no heap or RouteService search reuse."""
    distances = {source: Decimal(0)}
    for _ in range(len(graph.nodes) - 1):
        before = distances.copy()
        for edge in graph.edges.values():
            if edge.source in before:
                value = before[edge.source] + edge.length_m
                if edge.target not in distances or value < distances[edge.target]:
                    distances[edge.target] = value
        if distances == before:
            break
    return distances


def routes(nodes: int = 1000, edges: int = 5000, samples: int = 100, seed: int = 42) -> dict:
    if not 1 <= samples <= 1000:
        raise ValueError("Expected 1..1000 samples")
    graph = scale_graph(nodes, edges, seed)
    rng = random.Random(seed + 1)
    names = sorted(graph.nodes, key=int)
    queries = [
        (names[i % nodes], names[i % nodes]) if i % 20 == 0 else (rng.choice(names), rng.choice(names))
        for i in range(samples)
    ]
    topology = [(e.id, e.source, e.target, str(e.length_m)) for e in graph.edges.values()]
    rows = []
    for source, target in queries:
        expected = reference(graph, source)[target]
        started = perf_counter()
        route = graph.shortest_path(graph.version, source, target)
        elapsed = (perf_counter() - started) * 1000
        cursor, length, valid = source, Decimal(0), True
        for identity in route.edge_ids:
            edge = graph.edges[identity]
            valid = valid and cursor == edge.source
            cursor, length = edge.target, length + edge.length_m
        correct = (
            valid and cursor == target and length == expected and route.distance_m == float(expected)
        )
        rows.append(
            {
                "from": source,
                "to": target,
                "distance_m": route.distance_m,
                "reference_m": float(expected),
                "edge_count": len(route.edge_ids),
                "correct": correct,
                "latency_ms": elapsed,
            }
        )
    latency = distribution([r["latency_ms"] for r in rows])
    return {
        "network_version": graph.version,
        "nodes": nodes,
        "edges": edges,
        "samples": samples,
        "seed": seed,
        "input_sha256": digest({"topology": topology, "queries": queries}),
        "reference": "independent Bellman-Ford; outside measured interval",
        "scope": "In-memory directed synthetic graph; complete shortest_path including reconstruction/DTO. "
        "Excludes database load, map provider and reference algorithm.",
        "latency_ms": latency,
        "correct_count": sum(r["correct"] for r in rows),
        "scale_requirement_satisfied": nodes == 1000 and edges == 5000 and samples >= 100,
        "target_met": all(r["correct"] for r in rows) and latency["p95"] <= 1000,
        "rows": rows,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="D90 route scale and full dispatch round measurement")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--routes-only", action="store_true")
    args = parser.parse_args(argv)
    from app.core.config import settings

    if args.out.exists():
        raise ValueError("Evidence already exists; choose a new filename")
    result = {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "route": routes(seed=args.seed),
    }
    try:
        result["code_revision"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        result["code_revision"] = "unknown"
    result["source_sha256"] = digest(Path(__file__).read_text("utf8"))
    if not args.routes_only:
        model, pin = settings.eta_model_manifest, settings.eta_model_sha256
        try:
            settings.eta_model_manifest = settings.eta_model_sha256 = None
            result["dispatch"] = measure(200, 30, args.seed)
        finally:
            settings.eta_model_manifest, settings.eta_model_sha256 = model, pin
        result["dispatch"]["target_met"] = result["dispatch"]["milliseconds"]["total"]["max"] <= 2000
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", "utf8")
    if not result["route"]["target_met"] or (
        "dispatch" in result and not result["dispatch"]["target_met"]
    ):
        raise SystemExit(1)
    print("D90 measured evidence written:", args.out)


if __name__ == "__main__":
    main()
