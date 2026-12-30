"""D12 durable queue and versioned local artifacts. CPU work happens in a separate worker.

The deployment-owned registry maps opaque dataset versions to approved local files.
The public request never controls a path. Registry entries are pinned in each run.
"""

import argparse
import hashlib
import json
import logging
import platform
import subprocess
import time
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError, Page
from app.db.session import SessionLocal
from app.modules.auth.service import utcnow
from app.modules.order.read import aware, pk
from app.modules.order.requests import claim

from .experiment_schemas import (
    CreateExperiment,
    ExperimentConfig,
    ExperimentDetail,
    ExperimentReceipt,
    ExperimentSummary,
)
from .features import canonical, digest, network_snapshot
from .forest import load, read_json
from .models import AlgorithmRun
from .routing import RouteService

log = logging.getLogger(__name__)
LIMIT = 128 * 1024 * 1024


def registry_entry(version: str) -> dict:
    if settings.experiment_registry is None:
        raise BusinessError(503, "EXPERIMENT_NOT_CONFIGURED", "尚未配置可信实验数据目录")
    try:
        registry = read_json(settings.experiment_registry, 1024 * 1024)
        entry = registry[version]
        if not isinstance(entry, dict) or not isinstance(entry["network_version"], str):
            raise TypeError("Invalid registry entry")
        if len(entry["network_version"]) > 64:
            raise ValueError("Invalid network version")
        # Relative paths are relative to the trusted registry, never the HTTP caller.
        parent = settings.experiment_registry.resolve().parent
        for key in ("dataset", "model_manifest"):
            if key in entry:
                entry[key] = str((parent / entry[key]).resolve())
        for key in ("manifest_sha256", "trajectories_sha256", "model_sha256", "network_sha256"):
            if key in entry and (
                len(entry[key]) != 64 or any(c not in "0123456789abcdef" for c in entry[key])
            ):
                raise ValueError("Invalid pinned digest")
        return entry
    except KeyError as exc:
        raise BusinessError(422, "EXPERIMENT_DATASET_INVALID", "实验数据版本未登记或配置不完整") from exc
    except (OSError, ValueError, TypeError) as exc:
        raise BusinessError(503, "EXPERIMENT_NOT_CONFIGURED", "可信实验目录配置无效") from exc


def create(db: Session, account_id: int, body: CreateExperiment, key: str) -> ExperimentReceipt:
    try:
        record, replay = claim(
            db, account_id, "experiment.create", "algorithm-runs", body.model_dump(mode="json"), key
        )
        if replay:
            result = ExperimentReceipt.model_validate(record.result_json)
            db.commit()
            return result
        entry = registry_entry(body.dataset_version)
        if body.type in ("ETA", "FULL") and not all(
            k in entry
            for k in (
                "dataset",
                "model_manifest",
                "model_sha256",
                "manifest_sha256",
                "trajectories_sha256",
            )
        ):
            raise BusinessError(422, "EXPERIMENT_DATASET_INVALID", "ETA实验需要已锁定的数据及模型摘要")
        try:
            snapshot = network_snapshot(db, entry["network_version"])
        except ValueError as exc:
            raise BusinessError(422, "EXPERIMENT_DATASET_INVALID", "实验路网版本不可用") from exc
        fingerprint = digest(snapshot)
        if entry.get("network_sha256", fingerprint) != fingerprint:
            raise BusinessError(422, "EXPERIMENT_DATASET_INVALID", "路网内容与登记版本不符")
        entry["network_sha256"] = fingerprint
        run = AlgorithmRun(
            run_type=body.type.value,
            dataset_version=body.dataset_version,
            config_json={
                "parameters": body.config.model_dump(mode="json"),
                "trusted": entry,
                "created_at": aware(utcnow()).isoformat(),
                "creator_id": str(account_id),
                "versions": {
                    "network_version": entry["network_version"],
                    "network_sha256": fingerprint,
                    "synthetic": snapshot["synthetic"],
                },
            },
            status="CREATED",
        )
        db.add(run)
        db.flush()
        result = ExperimentReceipt(run_id=str(run.id), status=run.status)
        record.status, record.result_json = "SUCCEEDED", result.model_dump(mode="json")
        db.commit()
        return result
    except Exception:
        db.rollback()
        raise


def summary(run: AlgorithmRun) -> ExperimentSummary:
    return ExperimentSummary(
        run_id=str(run.id),
        status=run.status,
        type=run.run_type,
        dataset_version=run.dataset_version,
        created_at=run.config_json["created_at"],
        started_at=aware(run.started_at),
        ended_at=aware(run.ended_at),
    )


def listing(db: Session, kind, status, page: int, page_size: int):
    query = select(AlgorithmRun)
    if kind is not None:
        query = query.where(AlgorithmRun.run_type == kind.value)
    if status is not None:
        query = query.where(AlgorithmRun.status == status.value)
    count = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(
        query.order_by(AlgorithmRun.id.desc()).offset((page - 1) * page_size).limit(page_size)
    )
    return Page(items=[summary(row) for row in rows], total=count, page=page, page_size=page_size)


def artifact_root() -> Path:
    return settings.private_file_root / "algorithm-runs"


def detail(db: Session, identity: str, artifact: str | None = None, offset: int = 0, limit: int = 100):
    run = db.get(AlgorithmRun, pk(db, identity))
    if run is None:
        raise BusinessError(404, "RESOURCE_NOT_FOUND", "实验不存在")
    stored = run.metrics_json or {}
    catalog = stored.get("artifacts", [])
    rows, total = [], 0
    if artifact is not None:
        entry = next((a for a in catalog if a["name"] == artifact and a["rows"] is not None), None)
        if entry is None:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "逐行产物不存在或实验尚未完成")
        path = artifact_root() / str(run.id) / entry["name"]
        try:
            with path.open("rb") as stream:
                raw = stream.read(LIMIT + 1)
            if len(raw) > LIMIT or hashlib.sha256(raw).hexdigest() != entry["sha256"]:
                raise ValueError("Artifact integrity failure")
            lines = raw.splitlines()
            if len(lines) != entry["rows"]:
                raise ValueError("Artifact row count mismatch")
            total = len(lines)
            rows = [json.loads(line) for line in lines[offset : offset + limit]]
        except (OSError, ValueError) as exc:
            raise BusinessError(503, "EXPERIMENT_ARTIFACT_INVALID", "实验产物缺失或摘要不符") from exc
    return ExperimentDetail(
        **summary(run).model_dump(),
        config=run.config_json["parameters"],
        versions={**run.config_json["versions"], **stored.get("versions", {})},
        metrics=stored.get("metrics"),
        artifacts=catalog,
        failure_code=stored.get("failure_code"),
        artifact=artifact,
        rows=rows,
        offset=offset,
        total_rows=total,
    )


def file_digest(path: Path) -> str:
    result = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            size += len(chunk)
            if size > LIMIT:
                raise ValueError("Experiment input exceeds size limit")
            result.update(chunk)
    return result.hexdigest()


def calculate(run: AlgorithmRun, db: Session):
    from . import experiment_evaluation as evaluation
    from .dispatch_benchmark import measure
    from .training import load_dataset

    entry = run.config_json["trusted"]
    config = ExperimentConfig.model_validate(run.config_json["parameters"])
    snapshot = network_snapshot(db, entry["network_version"])
    if digest(snapshot) != entry["network_sha256"]:
        raise ValueError("Registered network changed after submission")
    _, graph = RouteService.load(db, entry["network_version"])
    db.expunge(run)
    db.rollback()  # No DB transaction is held while doing CPU work.
    metrics, artifacts = {}, {}
    versions = {
        "network_sha256": digest(snapshot),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "evaluator": "D12_V1",
    }
    try:
        versions["code_revision"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        versions["code_revision"] = "unknown"
    versions["code_sha256"] = {
        name: file_digest(Path(__file__).with_name(name))
        for name in (
            "experiment_evaluation.py",
            "experiments.py",
            "dispatch.py",
            "hungarian.py",
            "routing.py",
            "forest.py",
            "features.py",
            "dispatch_benchmark.py",
            "simulation.py",
        )
    }
    versions["dispatch_algorithm"] = evaluation.ALGORITHM
    versions["baseline_algorithm"] = evaluation.GREEDY
    versions["dispatch_simulator"] = evaluation.SIMULATOR
    versions["weight_version"] = evaluation.WEIGHT_VERSION
    versions["business_clock"] = evaluation.CLOCK.isoformat()
    versions["model_clock_policy"] = "offline prediction evaluated at each sample departure"
    if run.run_type in ("DISPATCH", "FULL"):
        metrics["dispatch"], artifacts["dispatch.jsonl"] = evaluation.evaluate_dispatch(
            graph, snapshot, config
        )
    if run.run_type in ("ETA", "FULL"):
        folder = Path(entry["dataset"])
        if (
            file_digest(folder / "manifest.json") != entry["manifest_sha256"]
            or file_digest(folder / "trajectories.jsonl") != entry["trajectories_sha256"]
        ):
            raise ValueError("Pinned dataset changed")
        splits, metadata = load_dataset(folder)
        forest = load(Path(entry["model_manifest"]), entry["model_sha256"])
        metrics["eta"], artifacts["eta-predictions.jsonl"] = evaluation.evaluate_eta(
            splits, metadata, forest, snapshot
        )
        versions["model_version"] = forest.manifest["model_version"]
        versions["model_manifest_sha256"] = entry["model_sha256"]
    if run.run_type in ("ROUTING", "FULL"):
        metrics["routing"], artifacts["routes.jsonl"] = evaluation.evaluate_routing(graph, config)
    if run.run_type in ("PERFORMANCE", "FULL"):
        # The dedicated offline worker is single-threaded. Restore deployment
        # settings even on failure; serving ETA configuration must not affect a
        # fixed historical benchmark in this independent process.
        model_path, model_pin = settings.eta_model_manifest, settings.eta_model_sha256
        try:
            settings.eta_model_manifest = settings.eta_model_sha256 = None
            metrics["dispatch_performance"] = measure(
                config.performance_size, config.performance_repeats, config.seeds[0]
            )
        finally:
            settings.eta_model_manifest, settings.eta_model_sha256 = model_path, model_pin
        stats = metrics["dispatch_performance"]
        artifacts["performance.jsonl"] = [
            {"round": index + 1, "milliseconds": row, "matching_sha256": stats["matching_sha256"]}
            for index, row in enumerate(stats.pop("rounds_ms"))
        ]
        stats["target_met"] = stats["milliseconds"]["total"]["max"] <= 2000
        # D09's benchmark imports its private teaching network; do not mislabel the registered graph.
        stats["scope"] += "; fixed D09 teaching benchmark, independent of registered network"
    folder = artifact_root() / str(run.id)
    folder.mkdir(parents=True, exist_ok=False)
    catalog = []
    for name, rows in artifacts.items():
        raw = b"\n".join(canonical(row) for row in rows) + b"\n"
        if len(raw) > LIMIT:
            raise ValueError("Experiment artifact exceeds size limit")
        (folder / name).write_bytes(raw)
        catalog.append(
            {
                "name": name,
                "sha256": hashlib.sha256(raw).hexdigest(),
                "bytes": len(raw),
                "rows": len(rows),
            }
        )
    report = canonical(
        {"config": config.model_dump(mode="json"), "versions": versions, "metrics": metrics}
    )
    (folder / "report.json").write_bytes(report)
    catalog.append(
        {
            "name": "report.json",
            "sha256": hashlib.sha256(report).hexdigest(),
            "bytes": len(report),
            "rows": None,
        }
    )
    return {"metrics": metrics, "versions": versions, "artifacts": catalog}, str(run.id)


def run_next() -> str | None:
    """Atomic compare-and-set claim; competing workers never evaluate the same run."""
    with SessionLocal() as db:
        identity = db.scalar(
            select(AlgorithmRun.id)
            .where(AlgorithmRun.status == "CREATED")
            .order_by(AlgorithmRun.id)
            .limit(1)
        )
        if identity is None:
            return None
        changed = db.execute(
            update(AlgorithmRun)
            .where(AlgorithmRun.id == identity, AlgorithmRun.status == "CREATED")
            .values(status="RUNNING", started_at=utcnow())
        ).rowcount
        db.commit()
        if changed != 1:
            return None
        run = db.get(AlgorithmRun, identity)
        try:
            result, location = calculate(run, db)
            status = "SUCCEEDED"
        except Exception:
            log.exception("Experiment %s failed", identity)
            db.rollback()
            result, location, status = {"failure_code": "EXPERIMENT_EXECUTION_FAILED"}, None, "FAILED"
        db.execute(
            update(AlgorithmRun)
            .where(AlgorithmRun.id == identity, AlgorithmRun.status == "RUNNING")
            .values(status=status, metrics_json=result, artifact_path=location, ended_at=utcnow())
        )
        db.commit()
        return str(identity)


def main(argv=None):
    parser = argparse.ArgumentParser(description="D12 durable offline experiment worker")
    parser.add_argument("--watch", action="store_true")
    parser.add_argument(
        "--fail-interrupted", type=int, help="Operator-only: mark a stopped worker's RUNNING run failed"
    )
    args = parser.parse_args(argv)
    if args.fail_interrupted is not None:
        with SessionLocal.begin() as db:
            changed = db.execute(
                update(AlgorithmRun)
                .where(AlgorithmRun.id == args.fail_interrupted, AlgorithmRun.status == "RUNNING")
                .values(
                    status="FAILED",
                    ended_at=utcnow(),
                    metrics_json={"failure_code": "WORKER_INTERRUPTED"},
                )
            ).rowcount
        print("marked interrupted:", changed)
        return
    try:
        while True:
            identity = run_next()
            if identity:
                print("experiment processed:", identity, flush=True)
            if not args.watch:
                break
            if identity is None:
                time.sleep(2)
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
