"""Validated, append-only road-network import. Run with python -m ...network_import FILE."""

import argparse
import hashlib
import json
from decimal import Decimal
from pathlib import Path

from pydantic import Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.common.contracts import ContractModel
from app.core.config import settings

from .models import RoadEdge, RoadNetwork, RoadNode
from .schemas import CoordinateSystem, PointDTO

DATA = Path(__file__).resolve().parents[4] / "data/road_network/campus-demo-v1.json"


class ImportNode(ContractModel):
    code: str = Field(min_length=1, max_length=32)
    name: str = Field(min_length=1, max_length=100)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    pickup_allowed: bool = True


class ImportEdge(ContractModel):
    source: str
    target: str
    length_m: Decimal = Field(gt=0, le=999999999, decimal_places=3, allow_inf_nan=False)
    speed_limit_kmh: Decimal = Field(gt=0, le=9999, decimal_places=2, allow_inf_nan=False)
    signal_count: int = Field(ge=0, le=65535)
    geometry: list[PointDTO] = Field(min_length=2)
    enabled: bool = True


class NetworkFile(ContractModel):
    version: str = Field(min_length=1, max_length=40)
    source_name: str = Field(min_length=1, max_length=200)
    license_note: str = Field(min_length=1, max_length=500)
    synthetic: bool
    coord_system: CoordinateSystem
    bounds: tuple[float, float, float, float]
    historical: dict | None = None
    nodes: list[ImportNode] = Field(min_length=1)
    edges: list[ImportEdge]

    @model_validator(mode="after")
    def valid_topology(self):
        nodes = {n.code: n for n in self.nodes}
        if len(nodes) != len(self.nodes):
            raise ValueError("Duplicate node code")
        w, s, e, n = self.bounds
        if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
            raise ValueError("Invalid rectangular service boundary")
        for node in self.nodes:
            if not (w <= node.longitude <= e and s <= node.latitude <= n):
                raise ValueError("Node outside service boundary")
        for edge in self.edges:
            if edge.source not in nodes or edge.target not in nodes:
                raise ValueError("Unknown edge endpoint")
            start, end = nodes[edge.source], nodes[edge.target]
            if any(p.coord_system != self.coord_system for p in edge.geometry):
                raise ValueError("Mixed coordinate systems")
            for p in edge.geometry:
                if not (w <= p.longitude <= e and s <= p.latitude <= n):
                    raise ValueError("Geometry outside service boundary")
            if (edge.geometry[0].longitude, edge.geometry[0].latitude) != (
                start.longitude,
                start.latitude,
            ) or (edge.geometry[-1].longitude, edge.geometry[-1].latitude) != (
                end.longitude,
                end.latitude,
            ):
                raise ValueError("Geometry direction must follow edge endpoints")
        if self.historical is not None:
            from .eta import HistoricalBasis

            HistoricalBasis.model_validate(self.historical)
        return self


def import_network(db: Session, path: Path, *, enable: bool = False) -> RoadNetwork:
    payload = path.read_text("utf8")
    data = NetworkFile.model_validate_json(payload)
    if data.synthetic and settings.app_env == "production":
        raise ValueError("Synthetic road networks are restricted to development/test")
    canonical = json.dumps(data.model_dump(mode="json"), sort_keys=True, separators=(",", ":"))
    digest = hashlib.sha256(canonical.encode()).hexdigest()
    existing = db.scalar(select(RoadNetwork).filter_by(version_tag=data.version))
    if existing:
        if existing.region_json.get("import_sha256") != digest:
            raise ValueError("Existing network versions are immutable; use a new version")
        return existing
    network = RoadNetwork(
        version_tag=data.version,
        source_name=data.source_name,
        license_note=data.license_note,
        coord_system=data.coord_system.value,
        enabled=enable,
        region_json={
            "bounds": list(data.bounds),
            "synthetic": data.synthetic,
            "historical": data.historical,
            "import_sha256": digest,
        },
    )
    db.add(network)
    db.flush()
    nodes = {}
    for item in data.nodes:
        node = RoadNode(
            network_id=network.id,
            node_code=item.code,
            name=item.name,
            longitude=Decimal(str(item.longitude)),
            latitude=Decimal(str(item.latitude)),
            pickup_allowed=item.pickup_allowed,
        )
        db.add(node)
        db.flush()
        nodes[item.code] = node.id
    for item in data.edges:
        db.add(
            RoadEdge(
                network_id=network.id,
                from_node_id=nodes[item.source],
                to_node_id=nodes[item.target],
                length_m=item.length_m,
                speed_limit_kmh=item.speed_limit_kmh,
                signal_count=item.signal_count,
                enabled=item.enabled,
                geometry_json=[p.model_dump(mode="json") for p in item.geometry],
            )
        )
    db.flush()
    return network


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--enable", action="store_true")
    args = parser.parse_args()
    from app.db.session import SessionLocal

    with SessionLocal.begin() as session:
        network = import_network(session, args.file, enable=args.enable)
        print(f"Imported {network.version_tag}, id={network.id}, enabled={network.enabled}")
