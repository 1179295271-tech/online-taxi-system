"""D09 full worker round. Only uses a private, temporary SQLite database."""

import argparse
import json
import platform
import sqlite3
from collections import Counter
from datetime import datetime, timedelta
from math import ceil
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory
from time import perf_counter

import sqlalchemy as sa
from sqlalchemy.orm import Session

from app.db.base import metadata
from app.modules.admin.models import PricingRuleVersion, VehicleType
from app.modules.auth.models import UserAccount
from app.modules.driver.models import DriverLocation, DriverProfile, Vehicle
from app.modules.order.models import DispatchOffer, RideOrder
from app.modules.order.schedule import scan

from .features import digest
from .hungarian import ALGORITHM, MAX_BATCH, WEIGHT_VERSION
from .models import RouteQuote
from .network_import import DATA, import_network
from .routing import RouteService
from .simulation import DEFAULT_SEED, SIMULATOR_VERSION, generate_trajectories

NOW = datetime(2027, 1, 2, 0, 0)


def _fixture(db: Session, size: int, seed: int) -> dict:
    network = import_network(db, DATA, enable=True)
    _, graph = RouteService.load(db)
    samples = generate_trajectories(db, count=size * 2, seed=seed)
    kind = VehicleType(code="DEMO", name="D09 测试车型")
    db.add(kind)
    db.flush()
    price = PricingRuleVersion(
        vehicle_type_id=kind.id,
        version_no=1,
        base_fare=8,
        base_distance_km=3,
        base_duration_min=10,
        price_per_km="1.8",
        price_per_min="0.3",
        effective_at=NOW,
    )
    db.add(price)
    db.flush()
    for i in range(size):
        service, pickup = samples[2 * i : 2 * i + 2]
        account, passenger = [
            UserAccount(
                phone=f"19{role}{i:08d}",
                password_hash="simulated",
                role=name,
                display_name="D09",
                identity_status="APPROVED",
            )
            for role, name in enumerate(("DRIVER", "PASSENGER"))
        ]
        db.add_all([account, passenger])
        db.flush()
        driver = DriverProfile(
            account_id=account.id,
            online=True,
            qualification_status="APPROVED",
            rating=str(3.0 + i % 21 / 10),
        )
        db.add(driver)
        db.flush()
        vehicle = Vehicle(
            driver_id=driver.id,
            vehicle_type_id=kind.id,
            plate_no=f"D09{i}",
            enabled=True,
            approval_status="APPROVED",
        )
        db.add(vehicle)
        db.flush()
        driver.active_vehicle_id = vehicle.id
        point = graph.nodes[graph.edges[pickup["edge_ids"][0]].source].point
        db.add(
            DriverLocation(
                driver_id=driver.id,
                longitude=point.longitude,
                latitude=point.latitude,
                coord_system="GCJ02",
                source="SIMULATED",
                received_at=NOW,
                collected_at=NOW,
            )
        )
        edges = service["edge_ids"]
        quote = RouteQuote(
            account_id=passenger.id,
            network_id=network.id,
            route_kind="SERVICE",
            from_node_id=int(graph.edges[edges[0]].source),
            to_node_id=int(graph.edges[edges[-1]].target),
            locations_json={"synthetic": True},
            edge_ids_json=edges,
            distance_m=service["actual_distance_m"],
            departure_at=NOW,
            eta_method="HISTORICAL",
            pricing_rule_id=price.id,
            expires_at=NOW + timedelta(minutes=2),
            created_at=NOW,
        )
        db.add(quote)
        db.flush()
        db.add(
            RideOrder(
                order_no=f"D09{i}",
                passenger_id=passenger.id,
                vehicle_type_id=kind.id,
                quote_id=quote.id,
                pricing_rule_id=price.id,
                order_type="IMMEDIATE",
                status="DISPATCHING",
                version=1,
                dispatch_at=NOW,
                accept_deadline=NOW + timedelta(minutes=5),
                created_at=NOW,
                estimated_end_at=NOW + timedelta(seconds=service["actual_duration_s"]),
            )
        )
    return {
        "network": graph.version,
        "nodes": len(graph.nodes),
        "edges": len(graph.edges),
        "historical": network.region_json["historical"]["version"],
    }


def measure(size: int = MAX_BATCH, repeats: int = 30, seed: int = DEFAULT_SEED) -> dict:
    if not 1 <= size <= MAX_BATCH or repeats < 1:
        raise ValueError("size must be 1..200, repeats must be positive")
    rounds = []
    signature = None
    with TemporaryDirectory() as folder:
        path = Path(folder) / "d09.sqlite"
        engine = sa.create_engine("sqlite:///" + path.as_posix())

        @sa.event.listens_for(engine, "connect")
        def enable_fk(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        try:
            metadata().create_all(engine)
            with Session(engine) as db, db.begin():
                info = _fixture(db, size, seed)
            # Restore the same committed input before each measured round.
            with engine.connect() as conn:
                raw = conn.connection.driver_connection
                snapshot = sqlite3.connect(":memory:")
                raw.backup(snapshot)
                try:
                    for _ in range(repeats):
                        snapshot.backup(raw)
                        plans = []
                        with Session(conn, expire_on_commit=False) as db:
                            start = perf_counter()
                            outcomes = scan(db, clock=lambda: NOW, limit=size, report=plans.append)
                            elapsed = perf_counter() - start
                            count = db.scalar(sa.select(sa.func.count(DispatchOffer.id)))
                            if (
                                count != len(plans[0].result.matches)
                                or count + len(plans[0].result.unmatched) != size
                                or len(outcomes) != count
                            ):
                                raise RuntimeError(
                                    f"Did not commit the proposed matches: {count} offers"
                                )
                            result = plans[0].result
                            pairs = [(p.order_id, p.driver_id, p.cost) for p in result.matches]
                            waiting = [(p.order_id, p.reason) for p in result.unmatched]
                            if signature is not None and (pairs, waiting) != signature:
                                raise RuntimeError("Inconsistent matching across identical inputs")
                            signature = pairs, waiting
                            rounds.append({**plans[0].timings, "total": elapsed})
                finally:
                    snapshot.close()
        finally:
            engine.dispose()
    stats = {}
    for key in rounds[0]:
        values = sorted(row[key] * 1000 for row in rounds)
        stats[key] = {
            "avg": round(mean(values), 3),
            "p95": round(values[ceil(0.95 * repeats) - 1], 3),
            "max": round(max(values), 3),
        }
    return {
        "python": platform.python_version(),
        "platform": platform.platform(),
        "sqlite": sqlite3.sqlite_version,
        "algorithm": ALGORITHM,
        "weights": WEIGHT_VERSION,
        "simulator": SIMULATOR_VERSION,
        "seed": seed,
        "size": size,
        "offers_per_round": len(pairs),
        "waiting_per_round": len(waiting),
        "wait_reasons": dict(Counter(reason for _, reason in waiting)),
        "repeats": repeats,
        **info,
        "milliseconds": stats,
        "totals_ms": [round(r["total"] * 1000, 3) for r in rounds],
        "rounds_ms": [{key: value * 1000 for key, value in row.items()} for row in rounds],
        "matching_sha256": digest({"pairs": pairs, "waiting": waiting}),
        "scope": "C10 synthetic inputs; SQLite file, scan through transaction commits; excludes setup and restore",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=200)
    parser.add_argument("--repeats", type=int, default=30)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    print(json.dumps(measure(**vars(parser.parse_args())), indent=2))
