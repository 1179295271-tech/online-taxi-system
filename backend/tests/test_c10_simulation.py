"""C10 仿真数据生成：可复现、按批次划分不跨集合、标签仅来自路网与独立扰动。"""

import itertools
import json
from datetime import timedelta
from decimal import Decimal

from sqlalchemy import select

from app.db.session import SessionLocal
from app.modules.intelligent import simulation
from app.modules.intelligent.dataset import TrajectorySample
from app.modules.intelligent.models import RoadEdge
from app.modules.intelligent.routing import RouteService


def test_batch_plan_matches_plan_and_never_crosses_splits():
    plan = simulation.batch_plan(5000)
    train = sum(b["count"] for b in plan if b["split"] == "train")
    validation = sum(b["count"] for b in plan if b["split"] == "validation")
    test = sum(b["count"] for b in plan if b["split"] == "test")
    assert (train, validation, test) == (3500, 750, 750)
    assert train + validation >= simulation.MINIMUM_REQUIRED["train+validation"]
    assert test >= simulation.MINIMUM_REQUIRED["test"]
    batch_ids = [b["batch_id"] for b in plan]
    assert len(batch_ids) == len(set(batch_ids))
    assert all(simulation.split_of_batch(b["batch_id"]) == b["split"] for b in plan)


def test_generate_is_reproducible_and_valid():
    with SessionLocal() as db:
        first = simulation.generate_trajectories(db, count=24, seed=42)
        second = simulation.generate_trajectories(db, count=24, seed=42)
        other = simulation.generate_trajectories(db, count=24, seed=43)
    assert first == second and first != other
    assert len(first) == 24
    assert len({r["trajectory_id"] for r in first}) == 24
    segments: dict[str, set[str]] = {}
    for record in first:
        sample = TrajectorySample.model_validate(record)
        assert sample.simulator_version == simulation.SIMULATOR_VERSION
        segments.setdefault(simulation.split_of_batch(sample.batch_id), set()).add(sample.segment_type)
    # 两个业务段在每个集合都有独立样本
    for split in ("train", "validation", "test"):
        assert segments[split] == {"PICKUP", "SERVICE"}


def test_labels_follow_network_edges_and_speed_limits():
    with SessionLocal() as db:
        network, _routes = RouteService.load(db)
        edges = {
            str(e.id): e
            for e in db.scalars(select(RoadEdge).filter_by(network_id=network.id, enabled=True))
        }
        records = simulation.generate_trajectories(db, count=16, seed=7)
    for record in records:
        sample = TrajectorySample.model_validate(record)
        assert sample.network_version == network.version_tag
        path = [edges[edge_id] for edge_id in sample.edge_ids]
        # 边序列首尾相连：有向路径合法
        for left, right in itertools.pairwise(path):
            assert left.to_node_id == right.from_node_id
        total = sum(e.length_m for e in path)
        assert abs(Decimal(str(sample.actual_distance_m)) - total) < Decimal("0.001")
        # 不受限速约束的最短时长下界（全速行驶、无信号等待）
        min_seconds = sum(float(e.length_m) * 3.6 / float(e.speed_limit_kmh) for e in path)
        assert min_seconds <= sample.actual_duration_s
        assert sample.arrived_at - sample.departure_at == timedelta(seconds=sample.actual_duration_s)


def test_cli_writes_reproducible_files_to_empty_directory(tmp_path):
    out = tmp_path / "sim"
    assert simulation.main(["--count", "12", "--seed", "7", "--out", str(out)]) == 0
    lines = (out / "trajectories.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(lines) == 12
    for line in lines:
        TrajectorySample.model_validate_json(line)
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["total"] == 12 and manifest["seed"] == 7
    assert sum(manifest["splits"].values()) == 12
    assert manifest["simulator_version"] == simulation.SIMULATOR_VERSION
    first = (out / "trajectories.jsonl").read_bytes()
    again = tmp_path / "sim-again"
    assert simulation.main(["--count", "12", "--seed", "7", "--out", str(again)]) == 0
    assert (again / "trajectories.jsonl").read_bytes() == first
