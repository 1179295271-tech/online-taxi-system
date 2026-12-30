"""C10 仿真轨迹数据生成：在独立路网上按路段推进，用受限速度、信号等待和独立扰动形成观测标签。

不使用 ETA 预测或任何模型输出作为标签；全部是合成数据（simulator_version = SIMULATOR_VERSION）。
默认计划 5000 条：3500 训练 / 750 验证 / 750 测试，按日期批次先划分，同轨迹不跨集合。
运行：python -m app.modules.intelligent.simulation --count 5000 --seed 42 --out data/simulation
"""

import argparse
import json
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.http import BusinessError

from .dataset import TrajectorySample
from .models import RoadEdge
from .routing import RouteService
from .schemas import SegmentType

SIMULATOR_VERSION = "sim-c10-v1"
DEFAULT_SEED = 42
PLAN_TOTAL = 5000
PLAN_SPLITS = {"train": 3500, "validation": 750, "test": 750}
MINIMUM_REQUIRED = {"train+validation": 1000, "test": 200}
BUSINESS_TZ = timezone(timedelta(hours=8))
DEFAULT_OUT = Path(__file__).resolve().parents[4] / "data/simulation"

_TRAIN_DAYS = tuple(f"2027-01-{day:02d}" for day in range(2, 9))
_VAL_DAYS = ("2027-01-09", "2027-01-10")
_TEST_DAYS = ("2027-01-11", "2027-01-12")
_SPLIT_DAYS = (("train", _TRAIN_DAYS), ("validation", _VAL_DAYS), ("test", _TEST_DAYS))

# 仿真参数（初值，可版本化调整）：实际速度取限速的 45%–95% 再加信号等待与独立扰动。
SPEED_FACTOR_RANGE = (0.45, 0.95)
SIGNAL_WAIT_RANGE_S = (0.0, 45.0)


def split_sizes(count: int) -> dict[str, int]:
    """按 70/15/15 划分计划：5000 → 3500/750/750。"""
    if count < 1:
        raise ValueError("count must be positive")
    train = round(count * 0.70)
    validation = round(count * 0.15)
    return {"train": train, "validation": validation, "test": count - train - validation}


def batch_plan(count: int) -> list[dict]:
    """批次计划：train 7 天、validation 2 天、test 2 天；同一批次/日期只属于一个集合。"""
    sizes = split_sizes(count)
    plan = []
    for split, days in _SPLIT_DAYS:
        base, extra = divmod(sizes[split], len(days))
        for i, day in enumerate(days):
            size = base + (1 if i < extra else 0)
            if size:
                plan.append(
                    {
                        "batch_id": f"batch-{day.replace('-', '')}",
                        "split": split,
                        "date": day,
                        "count": size,
                    }
                )
    return plan


def split_of_batch(batch_id: str) -> str:
    day = batch_id.removeprefix("batch-")
    date = f"{day[:4]}-{day[4:6]}-{day[6:8]}"
    for split, days in _SPLIT_DAYS:
        if date in days:
            return split
    raise ValueError(f"unknown batch_id: {batch_id}")


def _edge_attributes(db: Session, network_id: int) -> dict[str, tuple[Decimal, Decimal, int]]:
    rows = db.scalars(select(RoadEdge).filter_by(network_id=network_id, enabled=True))
    return {str(row.id): (row.length_m, row.speed_limit_kmh, row.signal_count) for row in rows}


def generate_trajectories(
    db: Session, *, count: int = PLAN_TOTAL, seed: int = DEFAULT_SEED
) -> list[dict]:
    """生成 count 条合成轨迹（字典列表，已是 TrajectorySample 的 JSON 模式）。"""
    network, routes = RouteService.load(db)
    attributes = _edge_attributes(db, network.id)
    nodes = sorted((key for key, node in routes.nodes.items() if node.pickup_allowed), key=int)
    if len(nodes) < 2:
        raise ValueError("road network needs at least two pickup nodes")
    records: list[dict] = []
    index = 0
    for batch in batch_plan(count):
        day_start = datetime.fromisoformat(batch["date"]).replace(tzinfo=BUSINESS_TZ)
        made = 0
        while made < batch["count"]:
            index += 1
            traj_seed = (seed * 100003 + index * 7919) % (2**31)
            rng = random.Random(traj_seed)
            for _ in range(50):
                origin = nodes[rng.randrange(len(nodes))]
                target = nodes[rng.randrange(len(nodes))]
                if target == origin:
                    continue
                try:
                    route = routes.shortest_path(network.version_tag, origin, target)
                except BusinessError:
                    continue
                break
            else:
                raise RuntimeError("road network has too few reachable pickup pairs")
            distance = Decimal(0)
            duration = 0.0
            for edge_id in route.edge_ids:
                length, limit, signals = attributes[edge_id]
                distance += length
                speed_kmh = float(limit) * rng.uniform(*SPEED_FACTOR_RANGE)
                duration += float(length) * 3.6 / speed_kmh
                for _ in range(signals):
                    duration += rng.uniform(*SIGNAL_WAIT_RANGE_S)
            duration_s = round(duration)
            departure = day_start + timedelta(
                minutes=rng.randint(6 * 60, 22 * 60), seconds=rng.randint(0, 59)
            )
            sample = TrajectorySample(
                trajectory_id=f"traj-c10-{index:05d}",
                batch_id=batch["batch_id"],
                network_version=network.version_tag,
                simulator_version=SIMULATOR_VERSION,
                random_seed=traj_seed,
                segment_type=SegmentType.PICKUP if index % 2 == 0 else SegmentType.SERVICE,
                edge_ids=list(route.edge_ids),
                departure_at=departure,
                arrived_at=departure + timedelta(seconds=duration_s),
                actual_distance_m=round(float(distance), 3),
                actual_duration_s=float(duration_s),
            )
            records.append(sample.model_dump(mode="json"))
            made += 1
        _ = batch  # 批次信息保留在 manifest
    return records


def write_dataset(records: list[dict], out_dir: Path, *, seed: int, count: int) -> dict:
    """写出 trajectories.jsonl 与 manifest.json，返回 manifest 内容。"""
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(record, ensure_ascii=False) for record in records]
    (out_dir / "trajectories.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    splits = split_sizes(count)
    manifest = {
        "simulator_version": SIMULATOR_VERSION,
        "network_version": records[0]["network_version"] if records else None,
        "seed": seed,
        "total": len(records),
        "splits": splits,
        "batches": batch_plan(count),
        "plan": {"total": PLAN_TOTAL, **PLAN_SPLITS},
        "minimum_required": MINIMUM_REQUIRED,
        "parameters": {
            "speed_factor_range": SPEED_FACTOR_RANGE,
            "signal_wait_range_s": SIGNAL_WAIT_RANGE_S,
        },
        "note": "合成观测标签：受限速度+信号等待+独立扰动；不含 ETA 预测或模型输出。",
        "files": {"trajectories": "trajectories.jsonl"},
    }
    (out_dir / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="C10 仿真轨迹数据生成")
    parser.add_argument("--count", type=int, default=PLAN_TOTAL)
    parser.add_argument("--seed", type=int, default=DEFAULT_SEED)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    from app.db.session import SessionLocal

    with SessionLocal() as db:
        records = generate_trajectories(db, count=args.count, seed=args.seed)
    manifest = write_dataset(records, args.out, seed=args.seed, count=args.count)
    print(
        f"wrote {manifest['total']} trajectories to {args.out} "
        f"(train={manifest['splits']['train']}, validation={manifest['splits']['validation']}, "
        f"test={manifest['splits']['test']})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
