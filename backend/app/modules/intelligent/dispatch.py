"""D09 matching over a single snapshot. No database writes or external map calls."""

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from time import perf_counter

from app.core.http import BusinessError

from .eta import EtaService
from .hungarian import ALGORITHM, SCALE, assign, cost_units
from .routing import RouteService
from .schemas import DispatchResult, MatchedPair, PlaceDTO, SegmentType, UnmatchedOrder


@dataclass(frozen=True)
class Demand:
    order_id: int
    version: int
    passenger_id: int
    vehicle_type_id: int
    quote_id: int
    network: str
    target: str
    start: datetime
    end: datetime


@dataclass(frozen=True)
class Candidate:
    driver_id: int
    version: int
    account_id: int
    vehicle_id: int
    vehicle_type_id: int
    position: PlaceDTO
    source: str
    collected_at: datetime
    received_at: datetime
    rating: Decimal
    load_s: Decimal


@dataclass(frozen=True)
class Network:
    graph: RouteService
    eta: EtaService
    synthetic: bool
    provider: bool = False


def match(
    demands: list[Demand],
    drivers: list[Candidate],
    networks: dict[str, Network],
    excluded: dict[tuple[int, int], str],
    now: datetime,
    timings: dict[str, float],
    *,
    selector: Callable = assign,
    algorithm_version: str = ALGORITHM,
    reference_pairs: dict | None = None,
) -> DispatchResult:
    """Rows are ordered by deadline/id, drivers by id. Timings are seconds per stage."""
    started = perf_counter()
    sources = {}
    trees = {}
    routes = {}
    for version, network in networks.items():
        if network.provider:
            for candidate in drivers:
                source = f"driver:{candidate.driver_id}"
                for order in demands:
                    pair = (order.order_id, candidate.driver_id)
                    if order.network == version and pair in (reference_pairs or {}):
                        sources[version, candidate.driver_id] = source
                        routes[version, source, order.target] = reference_pairs[pair][0]
            continue
        graph = network.graph
        for candidate in drivers:
            targets = {
                d.target
                for d in demands
                if d.network == version and (d.order_id, candidate.driver_id) not in excluded
            }
            if not targets:
                continue
            try:
                source = graph.match_node(version, candidate.position).node_id
            except BusinessError as exc:
                if exc.code not in {"NODE_NOT_MATCHED", "INVALID_COORDINATE"}:
                    raise
                continue
            sources[version, candidate.driver_id] = source
            if (version, source) not in trees:
                trees[version, source] = graph.tree_from(source)
            tree = trees[version, source]
            for target in sorted(targets):
                key = version, source, target
                if target in tree[0] and key not in routes:
                    routes[key] = graph.route_from_tree(source, target, tree)
    timings["routing"] = perf_counter() - started

    started = perf_counter()
    estimates = {
        key: networks[key[0]].eta.predict(route, now, SegmentType.PICKUP)
        for key, route in routes.items()
        if not networks[key[0]].provider
    }
    for order in demands:
        for candidate in drivers:
            pair = order.order_id, candidate.driver_id
            if pair in (reference_pairs or {}):
                estimates[order.network, f"driver:{candidate.driver_id}", order.target] = (
                    reference_pairs[pair][1]
                )
    timings["prediction"] = perf_counter() - started

    started = perf_counter()
    costs = {}
    matrix = []
    reasons = []
    for order in demands:
        row = []
        blocked = Counter()
        for driver in drivers:
            source = sources.get((order.network, driver.driver_id))
            key = order.network, source, order.target
            reason = excluded.get((order.order_id, driver.driver_id))
            if reason:
                blocked[reason] += 1
            elif order.network not in networks:
                blocked["NETWORK_UNAVAILABLE"] += 1
            elif networks[order.network].provider and (source is None or key not in routes):
                blocked["PICKUP_ROUTE_UNAVAILABLE"] += 1
            elif source is None:
                blocked["NODE_NOT_MATCHED"] += 1
            elif key not in routes:
                blocked["ROUTE_UNREACHABLE"] += 1
            elif estimates[key].duration_s is None:
                blocked["ETA_UNAVAILABLE"] += 1
            else:
                # Identical route, rating and recent load imply the same fixed-scale cost.
                slot = key, driver.rating, driver.load_s
                if slot not in costs:
                    costs[slot] = cost_units(
                        Decimal(str(routes[key].distance_m)),
                        Decimal(str(estimates[key].duration_s)),
                        driver.rating,
                        driver.load_s,
                    )
                row.append(costs[slot])
                continue
            row.append(None)
        matrix.append(row)
        if any(c is not None for c in row):
            reasons.append("WAIT_CAPACITY")
        elif blocked:
            reasons.append(blocked.most_common(1)[0][0])
        else:
            reasons.append("NO_ELIGIBLE_DRIVER")
    timings["matrix"] = timings.get("matrix", 0) + perf_counter() - started

    started = perf_counter()
    selection = selector(matrix)
    matches, unmatched = [], []
    for i, j in enumerate(selection):
        order = demands[i]
        if j is None:
            unmatched.append(UnmatchedOrder(order_id=str(order.order_id), reason=reasons[i]))
            continue
        driver = drivers[j]
        key = order.network, sources[order.network, driver.driver_id], order.target
        matches.append(
            MatchedPair(
                order_id=str(order.order_id),
                driver_id=str(driver.driver_id),
                cost=matrix[i][j] / SCALE,
                pickup_route=routes[key],
                pickup_eta=estimates[key],
            )
        )
    result = DispatchResult(
        algorithm_version=algorithm_version, calculated_at=now, matches=matches, unmatched=unmatched
    )
    timings["solve"] = perf_counter() - started
    return result
