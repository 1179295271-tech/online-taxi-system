"""D11 prediction-time features shared by offline training and online inference."""

import hashlib
import itertools
import json
import math
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import RoadEdge, RoadNetwork

FEATURE_VERSION = "eta-features-v1"
FEATURES = (
    "distance_m",
    "hour",
    "weekday",
    "workday",
    "peak",
    "edge_count",
    "signal_count",
    "weighted_speed_limit_kmh",
    "historical_speed_m_s",
    "service_segment",
)


def canonical(value) -> bytes:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf8")


def digest(value) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def network_snapshot(db: Session, version: str) -> dict:
    network = db.scalar(select(RoadNetwork).filter_by(version_tag=version, enabled=True))
    if network is None:
        raise ValueError("Network version is unavailable")
    edges = {
        str(edge.id): {
            "from": str(edge.from_node_id),
            "to": str(edge.to_node_id),
            "length_m": float(edge.length_m),
            "speed_limit_kmh": float(edge.speed_limit_kmh),
            "signal_count": edge.signal_count,
        }
        for edge in db.scalars(
            select(RoadEdge).filter_by(network_id=network.id, enabled=True).order_by(RoadEdge.id)
        )
    }
    if not edges:
        raise ValueError("Network has no enabled edges")
    return {
        "network_version": version,
        "synthetic": bool(network.region_json.get("synthetic")),
        "source": network.source_name,
        "license": network.license_note,
        "edges": edges,
    }


def vector(
    edge_ids: list[str],
    departure: datetime,
    segment: str,
    snapshot: dict,
    historical_speed: float,
    *,
    distance_m: float | None = None,
) -> list[float]:
    if departure.tzinfo is None or segment not in ("PICKUP", "SERVICE"):
        raise ValueError("Aware departure and supported segment required")
    if not math.isfinite(historical_speed) or historical_speed <= 0:
        raise ValueError("Training historical speed must be finite and positive")
    edges = [snapshot["edges"][identity] for identity in edge_ids]
    if any(a["to"] != b["from"] for a, b in itertools.pairwise(edges)):
        raise ValueError("Route edges are not directed and continuous")
    distance = sum(edge["length_m"] for edge in edges)
    if any(
        edge["length_m"] <= 0 or edge["speed_limit_kmh"] <= 0 or edge["signal_count"] < 0
        for edge in edges
    ):
        raise ValueError("Invalid static road features")
    if distance_m is not None and abs(distance_m - distance) > 0.01:
        raise ValueError("Route length disagrees with versioned road edges")
    local = departure.astimezone(timezone(timedelta(hours=8)))
    hour = local.hour + local.minute / 60 + local.second / 3600
    weekday = local.weekday()
    weighted = (
        sum(edge["length_m"] * edge["speed_limit_kmh"] for edge in edges) / distance if distance else 0
    )
    result = [
        distance,
        hour,
        weekday,
        int(weekday < 5),
        int(7 <= hour < 9 or 17 <= hour < 19),
        len(edges),
        sum(edge["signal_count"] for edge in edges),
        weighted,
        historical_speed,
        int(segment == "SERVICE"),
    ]
    if not all(math.isfinite(value) for value in result):
        raise ValueError("Features must be finite")
    return result
