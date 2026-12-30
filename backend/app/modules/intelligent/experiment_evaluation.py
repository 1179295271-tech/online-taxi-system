"""D12 offline evaluators. Common random inputs; no production business records are mutated."""

import copy
import math
import random
from collections import Counter
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from statistics import mean
from time import perf_counter

from app.core.http import BusinessError

from .dispatch import Candidate, Demand, Network, match
from .eta import EtaService, HistoricalBasis
from .features import digest
from .hungarian import ALGORITHM, WEIGHT_VERSION
from .schemas import PlaceDTO, SegmentType
from .training import metrics

SIMULATOR = "d12-dispatch-sim-v1"
GREEDY = "D12_NEAREST_GREEDY_V1"
SCENARIOS = ("BALANCED", "PEAK", "UNEVEN")
CLOCK = datetime(2027, 1, 13, 0, tzinfo=UTC)


def percentile(values: list[float], fraction: float):
    return sorted(values)[max(0, math.ceil(len(values) * fraction) - 1)] if values else None


def distribution(values: list[float]) -> dict:
    return {
        "count": len(values),
        "mean": mean(values) if values else None,
        "p50": percentile(values, 0.5),
        "p95": percentile(values, 0.95),
        "max": max(values) if values else None,
    }


def unit(seed: int, *key) -> float:
    """Counter-based common randomness, independent of strategy iteration order."""
    return int(digest([SIMULATOR, seed, *key])[:13], 16) / 16**13


def nearest_greedy(costs):
    """The matrix encodes eligibility; the baseline selects nearest feasible pickup."""
    available = set(range(len(costs[0]))) if costs else set()
    selected = []
    for row in costs:
        choices = [(row[j], j) for j in available if row[j] is not None]
        choice = min(choices)[1] if choices else None
        selected.append(choice)
        available.discard(choice)
    return selected


def simulate_inputs(graph, scenario: str, seed: int, size: int):
    rng = random.Random(seed)
    reachable = []
    for source in sorted(graph.nodes, key=int):
        if not graph.nodes[source].pickup_allowed:
            continue
        distances, _ = graph.tree_from(source)
        targets = [n for n in distances if n != source and graph.nodes[n].pickup_allowed]
        if targets:
            reachable.append((source, sorted(targets, key=int)))
    if len(reachable) < 2:
        raise ValueError("Dispatch experiments need two reachable pickup origins")
    # Choose distant, mutually reachable clusters. A disconnected pair would turn
    # spatial imbalance into a different experiment about unavailable service.
    distances = {origin: graph.tree_from(origin)[0] for origin, _ in reachable}
    clustered = [
        (float(values[target]), origin, target)
        for origin, values in distances.items()
        for target in values
        if target != origin and target in distances and origin in distances[target]
    ]
    if scenario == "UNEVEN" and not clustered:
        raise ValueError("Uneven scenario needs two mutually reachable clusters")
    _, driver_cluster, demand_cluster = max(clustered) if clustered else (0, None, None)
    count = max(1, size // 2) if scenario == "PEAK" else size
    drivers = []
    for i in range(count):
        origin = driver_cluster if scenario == "UNEVEN" else rng.choice(reachable)[0]
        point = graph.nodes[origin]
        drivers.append(
            Candidate(
                i + 1,
                0,
                i + 1,
                i + 1,
                1,
                PlaceDTO(name=point.name, node_id=origin, **point.point.model_dump()),
                "SIMULATED",
                CLOCK,
                CLOCK,
                Decimal(str(3 + rng.random() * 2)),
                Decimal(0),
            )
        )
    demands = []
    for i in range(size):
        origin, targets = (
            next(item for item in reachable if item[0] == demand_cluster)
            if scenario == "UNEVEN"
            else rng.choice(reachable)
        )
        demands.append(
            {
                "id": i + 1,
                "origin": origin,
                "destination": rng.choice(targets),
                "arrival_s": rng.randrange(20 if scenario == "PEAK" else 60),
            }
        )
    return demands, drivers


def observed_seconds(route, snapshot: dict, seed: int, *key) -> float:
    duration = 0.0
    for identity in route.edge_ids:
        edge = snapshot["edges"][identity]
        speed = edge["speed_limit_kmh"] * (0.45 + 0.5 * unit(seed, *key, identity, "speed"))
        duration += edge["length_m"] * 3.6 / speed
        duration += sum(
            45 * unit(seed, *key, identity, "signal", i) for i in range(edge["signal_count"])
        )
    return duration


def dispatch_summary(rows: list[dict]) -> dict:
    accepted = [row for row in rows if row["accepted"]]
    total_m = sum(row["pickup_m"] + row["service_m"] for row in rows)
    waits = [row["accept_wait_s"] for row in accepted]
    return {
        "orders": len(rows),
        "accepted": len(accepted),
        "success_rate": len(accepted) / len(rows) if rows else None,
        "unaccepted_fraction": 1 - len(accepted) / len(rows) if rows else None,
        "accept_wait_s": distribution(waits),
        "pickup_wait_s": distribution([row["pickup_wait_s"] for row in accepted]),
        "censored_wait_s": distribution([row["observed_wait_s"] for row in rows]),
        "empty_distance_m": sum(row["pickup_m"] for row in rows),
        "total_distance_m": total_m,
        "empty_mileage_ratio": sum(row["pickup_m"] for row in rows) / total_m if total_m else None,
        "unmatched_reasons": dict(Counter(row["reason"] for row in rows if not row["accepted"])),
    }


def dispatch_trial(graph, snapshot, scenario: str, seed: int, size: int, strategy: str):
    orders, candidates = simulate_inputs(graph, scenario, seed, size)
    input_sha = digest(
        {
            "orders": orders,
            "drivers": [
                {"id": c.driver_id, "node": c.position.node_id, "rating": str(c.rating)}
                for c in candidates
            ],
        }
    )
    basis = HistoricalBasis(
        version="d12-static-history-v1",
        source="fixed simulation comparison",
        synthetic=True,
        sample_count=1,
        observed_until=CLOCK - timedelta(days=30),
        valid_until=CLOCK + timedelta(days=365),
        distance_m="1000",
        duration_s="140",
    )

    # Explicit historical estimator prevents deployment settings changing the experiment.
    class OfflineEta(EtaService):
        def predict(self, route, departure_at, segment):
            from .schemas import EtaDTO, EtaMethod

            seconds = route.distance_m * 0.14
            return EtaDTO(
                segment_type=segment,
                duration_s=seconds,
                estimated_arrival_at=departure_at + timedelta(seconds=seconds),
                method=EtaMethod.HISTORICAL,
                updated_at=departure_at,
                model_version=None,
            )

    network = Network(graph, OfflineEta(graph.version, basis), True)
    free_at = {c.driver_id: 0.0 for c in candidates}
    current = {c.driver_id: c for c in candidates}
    blocked, offered_until, rows, accepted_ids = {}, {}, {}, set()
    end_s = max(o["arrival_s"] for o in orders) + 300
    for second in range(0, end_s + 2, 2):
        now = CLOCK + timedelta(seconds=second)
        waiting = [
            o
            for o in orders
            if o["id"] not in accepted_ids
            and o["arrival_s"] <= second < o["arrival_s"] + 300
            and offered_until.get(o["id"], 0) <= second
        ]
        available = [
            replace(c, collected_at=now, received_at=now)
            for identity, c in current.items()
            if free_at[identity] <= second
        ]
        if not waiting or not available:
            continue
        demands = [
            Demand(
                o["id"],
                1,
                o["id"],
                1,
                o["id"],
                graph.version,
                o["origin"],
                now,
                now + timedelta(hours=1),
            )
            for o in waiting
        ]
        # Baseline order stays arrival/id order and selects minimum pickup distance.
        demands.sort(key=lambda d: (orders[d.order_id - 1]["arrival_s"], d.order_id))
        if strategy == GREEDY:

            def selector(matrix, demands=demands, available=available):
                distances = []
                for i, demand in enumerate(demands):
                    row = []
                    for j, candidate in enumerate(available):
                        if matrix[i][j] is None:
                            row.append(None)
                        else:
                            route = graph.shortest_path(
                                graph.version, candidate.position.node_id, demand.target
                            )
                            row.append(route.distance_m)
                    distances.append(row)
                return nearest_greedy(distances)
        else:
            selector = None
        plan = match(
            demands,
            available,
            {graph.version: network},
            blocked,
            now,
            {},
            **({"selector": selector, "algorithm_version": GREEDY} if selector else {}),
        )
        for item in plan.unmatched:
            rows.setdefault(int(item.order_id), {})["reason"] = item.reason
        for pair in plan.matches:
            identity, driver_id = int(pair.order_id), int(pair.driver_id)
            order = orders[identity - 1]
            accepted = unit(seed, identity, driver_id, "accept") >= 0.12
            response = 5 if accepted else 30
            offered_until[identity] = second + response
            free_at[driver_id] = second + response
            if not accepted:
                blocked[identity, driver_id] = "DRIVER_REJECTED"
                rows.setdefault(identity, {})["reason"] = "DRIVER_REJECTED"
                continue
            if second + response >= order["arrival_s"] + 300:
                rows.setdefault(identity, {})["reason"] = "ACCEPT_DEADLINE"
                continue
            pickup = observed_seconds(pair.pickup_route, snapshot, seed, identity, driver_id, "pickup")
            service = graph.shortest_path(graph.version, order["origin"], order["destination"])
            duration = observed_seconds(service, snapshot, seed, identity, "service")
            wait = second + response - order["arrival_s"]
            rows[identity] = {
                "accepted": True,
                "driver_id": str(driver_id),
                "accept_wait_s": wait,
                "pickup_wait_s": wait + pickup,
                "observed_wait_s": wait,
                "pickup_m": pair.pickup_route.distance_m,
                "service_m": service.distance_m,
                "reason": None,
            }
            accepted_ids.add(identity)
            free_at[driver_id] = second + response + pickup + duration
            node = graph.nodes[order["destination"]]
            current[driver_id] = replace(
                current[driver_id],
                position=PlaceDTO(name=node.name, node_id=node.id, **node.point.model_dump()),
                load_s=current[driver_id].load_s + Decimal(str(pickup + duration)),
            )
    output = []
    for order in orders:
        row = rows.get(order["id"], {})
        if not row.get("accepted"):
            row = {
                "accepted": False,
                "driver_id": None,
                "accept_wait_s": None,
                "pickup_wait_s": None,
                "observed_wait_s": 300,
                "pickup_m": 0,
                "service_m": 0,
                "reason": row.get("reason", "NO_IDLE_DRIVER"),
            }
        output.append(
            {
                "scenario": scenario,
                "seed": seed,
                "strategy": strategy,
                "input_sha256": input_sha,
                "order_id": str(order["id"]),
                "arrival_s": order["arrival_s"],
                **row,
            }
        )
    return output


def evaluate_dispatch(graph, snapshot, config):
    all_rows, results = [], {}
    for scenario in SCENARIOS:
        by_strategy = {}
        trials = []
        for strategy in (GREEDY, ALGORITHM):
            rows = []
            for seed in config.seeds:
                trial = dispatch_trial(graph, snapshot, scenario, seed, config.size, strategy)
                rows.extend(trial)
                trials.append({"seed": seed, "strategy": strategy, **dispatch_summary(trial)})
            all_rows.extend(rows)
            by_strategy[strategy] = dispatch_summary(rows)
        baseline, weighted = by_strategy[GREEDY], by_strategy[ALGORITHM]
        before, after = baseline["accept_wait_s"]["mean"], weighted["accept_wait_s"]["mean"]
        improvement = (before - after) / before if before and after is not None else None
        drop = baseline["success_rate"] - weighted["success_rate"]
        results[scenario] = {
            "strategies": by_strategy,
            "trials": trials,
            "wait_reduction_fraction": improvement,
            "success_rate_drop_pp": drop * 100,
            "target_met": improvement is not None and improvement >= 0.05 and drop <= 0.02,
        }
    return {
        "scenarios": results,
        "simulator": SIMULATOR,
        "weights": WEIGHT_VERSION,
        "scope": "Synthetic offline offers; 2s polling, 5s acceptance/30s rejection, 300s deadline. "
        "Waits are conditional on acceptance; censored waits and nonacceptance are separate. "
        "Mileage is the full committed pickup/service distance, including trips finishing after the offer horizon. "
        "No real-driver behavior or live transaction performance is inferred.",
    }, all_rows


def evaluate_eta(splits, metadata, forest, network):
    meta = forest.manifest
    if (
        meta["dataset"]["manifest_sha256"] != metadata["manifest_sha256"]
        or meta["dataset"]["trajectories_sha256"] != metadata["trajectories_sha256"]
        or meta["network_sha256"] != digest(network)
    ):
        raise ValueError("ETA evaluation must use the model's locked independent dataset and network")
    for split, samples in splits.items():
        if [s.trajectory_id for s in samples] != meta["split_membership"][split]:
            raise ValueError("ETA split membership differs from locked training manifest")
    from .features import vector
    from .schemas import RouteDTO, RouteSource

    rows = []
    for sample in splits["test"]:
        speed = meta["historical_speed_m_s"][sample.segment_type]
        baseline = sample.actual_distance_m / speed
        started = perf_counter()
        prediction, failure = None, None
        try:
            edges = [network["edges"][identity] for identity in sample.edge_ids]
            # Validate edge continuity and static distance before both compared predictions.
            vector(
                sample.edge_ids,
                sample.departure_at,
                sample.segment_type,
                network,
                speed,
                distance_m=sample.actual_distance_m,
            )
            route = RouteDTO(
                source=RouteSource.SELF_DIJKSTRA,
                network_version=network["network_version"],
                from_node_id=edges[0]["from"] if edges else "1",
                to_node_id=edges[-1]["to"] if edges else "1",
                edge_ids=sample.edge_ids,
                distance_m=sample.actual_distance_m,
                polyline=[],
            )
            prediction = forest.predict(
                route,
                sample.departure_at,
                sample.segment_type,
                now=sample.departure_at,
                network_sha256=digest(network),
                production=False,
            )
        except (ValueError, KeyError, ArithmeticError):
            failure = "RF_UNAVAILABLE"
        rows.append(
            {
                "trajectory_id": sample.trajectory_id,
                "batch_id": sample.batch_id,
                "segment_type": sample.segment_type.value,
                "actual_duration_s": sample.actual_duration_s,
                "rf_duration_s": prediction,
                "historical_duration_s": baseline,
                "served_duration_s": prediction if prediction is not None else baseline,
                "fallback": prediction is None,
                "failure_code": failure,
                "prediction_ms": (perf_counter() - started) * 1000,
            }
        )
    groups = {}
    for segment in SegmentType:
        selected = [row for row in rows if row["segment_type"] == segment]
        labels = [r["actual_duration_s"] for r in selected]
        comparison = {
            name: metrics(labels, [r[column] for r in selected])
            for name, column in (
                ("rf", "rf_duration_s"),
                ("historical", "historical_duration_s"),
                ("served", "served_duration_s"),
            )
        }
        rf = comparison["rf"]
        groups[segment.value] = {
            **comparison,
            "fallback_count": sum(r["fallback"] for r in selected),
            "latency_ms": distribution([r["prediction_ms"] for r in selected]),
            "target_met": rf["failure_count"] == 0
            and rf["mae_minutes"] is not None
            and rf["mae_minutes"] <= 3
            and rf["mape_percent"] is not None
            and rf["mape_percent"] <= 20,
            "mae_improves_baseline": rf["mae_minutes"] is not None
            and rf["mae_minutes"] < comparison["historical"]["mae_minutes"],
        }
    return {
        "segments": groups,
        "test_count": len(rows),
        "training_performed": False,
        "dataset": metadata,
        "model_version": meta["model_version"],
        "synthetic": meta["synthetic"],
        "scope": "Locked date/batch test; offline prediction clock equals departure. "
        "Re-evaluation only, no refit or parameter selection; synthetic accuracy is not real-road accuracy.",
    }, rows


def evaluate_routing(graph, config):
    rng = random.Random(config.seeds[0])
    nodes = sorted(graph.nodes, key=int)
    rows = []
    # Bellman-Ford is independent of Dijkstra and covers directed/unreachable pairs.
    for i in range(config.route_samples):
        source, target = rng.choice(nodes), rng.choice(nodes)
        distances = {source: Decimal(0)}
        for _ in range(len(nodes) - 1):
            before = copy.copy(distances)
            for edge in graph.edges.values():
                if edge.source in before:
                    value = before[edge.source] + edge.length_m
                    if edge.target not in distances or value < distances[edge.target]:
                        distances[edge.target] = value
            if before == distances:
                break
        started = perf_counter()
        try:
            route = graph.shortest_path(graph.version, source, target)
        except BusinessError as exc:
            if exc.code != "ROUTE_UNREACHABLE":
                raise
            route = None
        elapsed = (perf_counter() - started) * 1000
        valid = (route is None and target not in distances) or (
            route is not None
            and target in distances
            and abs(route.distance_m - float(distances[target])) < 0.001
        )
        if route is not None:
            cursor, total = source, Decimal(0)
            for identity in route.edge_ids:
                edge = graph.edges[identity]
                valid = valid and edge.source == cursor
                cursor, total = edge.target, total + edge.length_m
            valid = valid and cursor == target and abs(float(total) - route.distance_m) < 0.001
        rows.append(
            {
                "sample": i,
                "from_node_id": source,
                "to_node_id": target,
                "reachable": route is not None,
                "distance_m": route.distance_m if route else None,
                "reference_distance_m": float(distances[target]) if target in distances else None,
                "correct": valid,
                "latency_ms": elapsed,
            }
        )
    latency = distribution([r["latency_ms"] for r in rows])
    return {
        "count": len(rows),
        "correct_count": sum(r["correct"] for r in rows),
        "unreachable_count": sum(not r["reachable"] for r in rows),
        "latency_ms": latency,
        "nodes": len(nodes),
        "edges": len(graph.edges),
        "target_met": all(r["correct"] for r in rows) and latency["p95"] <= 1000,
        "scope": "Registered network only; graph size is reported and is not a 1000/5000-node benchmark.",
    }, rows
