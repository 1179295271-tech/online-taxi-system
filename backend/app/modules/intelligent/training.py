"""D11 reproducible batch-isolated RF training. Test labels are used only after selection.

python -m app.modules.intelligent.training --dataset ../data/simulation --out ../artifacts/eta/v1
"""

import argparse
import hashlib
import importlib.metadata
import itertools
import json
import math
import platform
import subprocess
import time
from collections import Counter
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

from .dataset import TrajectorySample
from .features import FEATURE_VERSION, FEATURES, canonical, digest, network_snapshot, vector
from .forest import Forest, model_identity, read_json

SPLITS = ("train", "validation", "test")
PARAMETERS = (
    {"n_estimators": 100, "max_depth": 15, "min_samples_leaf": 3},
    {"n_estimators": 100, "max_depth": 10, "min_samples_leaf": 5},
    {"n_estimators": 100, "max_depth": 20, "min_samples_leaf": 3},
)


def load_dataset(folder: Path, *, allow_small: bool = False) -> tuple[dict, dict]:
    manifest = read_json(folder / "manifest.json", 4 * 1024 * 1024)
    batches = {}
    dates = {}
    declared_counts = {}
    for batch in manifest["batches"]:
        identity, split, day = batch["batch_id"], batch["split"], batch["date"]
        if identity in batches or split not in SPLITS or (day in dates and dates[day] != split):
            raise ValueError("Duplicate batch or cross-split date leakage")
        datetime.fromisoformat(day)
        batches[identity], dates[day] = split, split
        declared_counts[identity] = batch["count"]
    samples = {split: [] for split in SPLITS}
    seen = set()
    observed_counts = Counter()
    # Fixed filename, no path from an untrusted data manifest is followed.
    with (folder / "trajectories.jsonl").open(encoding="utf8") as stream:
        for line in stream:
            if len(line) > 1000000:
                raise ValueError("Oversized trajectory row")
            sample = TrajectorySample.model_validate_json(line)
            if sample.trajectory_id in seen:
                raise ValueError(
                    "Duplicate trajectory identity; derived segments must be grouped before export"
                )
            seen.add(sample.trajectory_id)
            batch = next((b for b in manifest["batches"] if b["batch_id"] == sample.batch_id), None)
            if (
                batch is None
                or sample.network_version != manifest["network_version"]
                or sample.simulator_version != manifest["simulator_version"]
            ):
                raise ValueError("Sample differs from declared dataset provenance")
            day = sample.departure_at.astimezone(timezone(timedelta(hours=8))).date().isoformat()
            if day != batch["date"]:
                raise ValueError("Sample date differs from assigned batch")
            samples[batches[sample.batch_id]].append(sample)
            observed_counts[sample.batch_id] += 1
    counts = {key: len(value) for key, value in samples.items()}
    if (
        dict(observed_counts) != declared_counts
        or counts != manifest["splits"]
        or sum(counts.values()) != manifest["total"]
    ):
        raise ValueError("Dataset counts disagree with split manifest")
    if not all(samples.values()):
        raise ValueError("All three independent splits are required")
    for left, right in itertools.pairwise(SPLITS):
        if max(s.arrived_at for s in samples[left]) >= min(s.departure_at for s in samples[right]):
            raise ValueError("Split dates must be chronological and non-overlapping")
    if any(
        {s.segment_type.value for s in values} != {"PICKUP", "SERVICE"} for values in samples.values()
    ):
        raise ValueError("Each split must contain pickup and service segments")
    minimum = counts["train"] + counts["validation"] >= 1000 and counts["test"] >= 200
    if not minimum and not allow_small:
        raise ValueError(
            "Need >=1000 train/validation samples and >=200 independent test samples; use --allow-small for development only"
        )
    metadata = {
        "manifest_sha256": hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest(),
        "trajectories_sha256": hashlib.sha256((folder / "trajectories.jsonl").read_bytes()).hexdigest(),
        "counts": counts,
        "minimum_satisfied": minimum,
        "batches": manifest["batches"],
        "network_version": manifest["network_version"],
        "simulator_version": manifest["simulator_version"],
        "seed": manifest["seed"],
    }
    return samples, metadata


def historical_statistics(train: list[TrajectorySample]) -> dict[str, float]:
    speeds = {}
    for segment in ("PICKUP", "SERVICE"):
        positive = [
            s
            for s in train
            if s.segment_type == segment and s.actual_duration_s > 0 and s.actual_distance_m > 0
        ]
        if not positive:
            raise ValueError("Training split lacks positive historical observations for a segment")
        speeds[segment] = sum(s.actual_distance_m for s in positive) / sum(
            s.actual_duration_s for s in positive
        )
    return speeds


def matrix(samples, network, speeds):
    # Labels never enter the feature vector. Distance is recomputed from static edges.
    return [
        vector(
            s.edge_ids,
            s.departure_at,
            s.segment_type,
            network,
            speeds[s.segment_type],
            distance_m=s.actual_distance_m,
        )
        for s in samples
    ]


def export_forest(model) -> dict:
    trees = []
    for estimator in model.estimators_:
        tree = estimator.tree_
        trees.append(
            {
                "left": tree.children_left.tolist(),
                "right": tree.children_right.tolist(),
                "feature": tree.feature.tolist(),
                "threshold": tree.threshold.tolist(),
                "value": tree.value[:, 0, 0].tolist(),
            }
        )
    return {"trees": trees}


def metrics(labels: list[float], predictions: list[float | None]) -> dict:
    if len(labels) != len(predictions):
        raise ValueError("Evaluation labels and predictions must have equal lengths")
    valid = [
        (actual, predicted)
        for actual, predicted in zip(labels, predictions)
        if predicted is not None and math.isfinite(predicted) and predicted >= 0
    ]
    positive = [(actual, predicted) for actual, predicted in valid if actual > 0]
    return {
        "count": len(labels),
        "predicted_count": len(valid),
        "failure_count": len(labels) - len(valid),
        "zero_label_count": sum(y == 0 for y in labels),
        "mae_minutes": sum(abs(y - p) for y, p in valid) / len(valid) / 60 if valid else None,
        "mape_percent": sum(abs(y - p) / y for y, p in positive) / len(positive) * 100
        if positive
        else None,
        "positive_label_count": len(positive),
    }


def train(
    dataset: Path,
    out: Path,
    network: dict,
    *,
    seed: int = 42,
    allow_small: bool = False,
    validity_days: int = 180,
    candidates=PARAMETERS,
) -> dict:
    import numpy as np
    from sklearn.ensemble import RandomForestRegressor

    if out.exists():
        raise ValueError(
            "Output version already exists; choose a new directory to keep the test evaluation locked"
        )
    if not 1 <= validity_days <= 365 or not 0 <= seed < 2**32:
        raise ValueError("Invalid seed or validity interval")
    splits, dataset_meta = load_dataset(dataset, allow_small=allow_small)
    if network["network_version"] != dataset_meta["network_version"]:
        raise ValueError("Training network differs from dataset")
    # A version is tied to its exact source/edge attributes, not only its name.
    speeds = historical_statistics(splits["train"])
    train_x = np.asarray(matrix(splits["train"], network, speeds), dtype=np.float32)
    validation_x = np.asarray(matrix(splits["validation"], network, speeds), dtype=np.float32)
    train_y = [s.actual_duration_s for s in splits["train"]]
    validation_y = [s.actual_duration_s for s in splits["validation"]]
    scores, selected, selected_index = [], None, None
    for index, parameters in enumerate(candidates):
        candidate = RandomForestRegressor(**parameters, random_state=seed, n_jobs=1)
        candidate.fit(train_x, train_y)
        predicted = candidate.predict(validation_x).tolist()
        score = metrics(validation_y, predicted)
        if score["failure_count"] or score["mae_minutes"] is None:
            raise ValueError("Validation predictions are unusable")
        scores.append({"parameters": parameters, "metrics": score})
        if (
            selected_index is None
            or score["mae_minutes"] < scores[selected_index]["metrics"]["mae_minutes"]
        ):
            selected, selected_index = candidate, index
    if selected is None:
        raise ValueError("No model candidates")
    model = export_forest(selected)
    observed_until = max(
        s.arrived_at for key in ("train", "validation") for s in splits[key]
    ).astimezone(UTC)
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    except (OSError, subprocess.CalledProcessError):
        revision = "unknown"
    manifest = {
        "format": "eta-rf-json-v1",
        "feature_version": FEATURE_VERSION,
        "features": list(FEATURES),
        "model_version": "rf-" + digest(model)[:24],
        "model_sha256": digest(model),
        "network": network,
        "network_sha256": digest(network),
        "historical_speed_m_s": speeds,
        "observed_until": observed_until.isoformat(),
        "valid_until": (observed_until + timedelta(days=validity_days)).isoformat(),
        "synthetic": network["synthetic"] or dataset_meta["simulator_version"].startswith("sim-"),
        "minimum_satisfied": dataset_meta["minimum_satisfied"],
        "dataset": dataset_meta,
        "split_membership": {key: [s.trajectory_id for s in values] for key, values in splits.items()},
        "selected_parameters": scores[selected_index]["parameters"],
        "validation_candidates": scores,
        "seed": seed,
        "code_revision": revision,
        "code_sha256": {
            name: hashlib.sha256(Path(__file__).with_name(name).read_bytes()).hexdigest()
            for name in ("training.py", "features.py", "forest.py", "simulation.py")
        },
        "python": platform.python_version(),
        "dependencies": {
            name: importlib.metadata.version(name)
            for name in ("scikit-learn", "numpy", "scipy", "joblib", "threadpoolctl")
        },
    }
    manifest["model_version"] = model_identity(manifest)
    runtime = Forest(manifest, model)
    # The selected estimator is not refit on validation or test. Test is evaluated once here.
    test_x = np.asarray(matrix(splits["test"], network, speeds), dtype=np.float32)
    rf = [runtime.predict_vector(row.tolist()) for row in test_x]
    if not np.allclose(rf, selected.predict(test_x), rtol=1e-12, atol=1e-9):
        raise ValueError("Exported forest differs from sklearn predictions")
    baseline = [float(row[0]) / speeds[s.segment_type] for row, s in zip(test_x, splits["test"])]
    groups = {}
    for segment in ("PICKUP", "SERVICE"):
        indexes = [i for i, s in enumerate(splits["test"]) if s.segment_type == segment]
        labels = [splits["test"][i].actual_duration_s for i in indexes]
        groups[segment] = {
            "rf": metrics(labels, [rf[i] for i in indexes]),
            "historical": metrics(labels, [baseline[i] for i in indexes]),
            "fallback_count": 0,
        }
        group = groups[segment]["rf"]
        groups[segment]["target_met"] = (
            group["mae_minutes"] <= 3
            and group["mape_percent"] is not None
            and group["mape_percent"] <= 20
        )
    predictions = [
        {
            "trajectory_id": s.trajectory_id,
            "batch_id": s.batch_id,
            "segment_type": s.segment_type,
            "actual_duration_s": s.actual_duration_s,
            "rf_duration_s": rf[i],
            "historical_duration_s": baseline[i],
        }
        for i, s in enumerate(splits["test"])
    ]
    started = time.perf_counter()
    for row in test_x:
        runtime.predict_vector(row.tolist())
    elapsed = time.perf_counter() - started
    report = {
        "model_version": manifest["model_version"],
        "dataset": dataset_meta,
        "segments": groups,
        "test_evaluations": 1,
        "fit_split": "train",
        "selection_split": "validation",
        "synthetic": manifest["synthetic"],
        "latency": {"total_seconds": elapsed, "per_prediction_ms": elapsed * 1000 / len(test_x)},
        "note": "Independent date/batch holdout; synthetic metrics do not measure real-road accuracy.",
    }
    # Exclusive directory creation prevents two jobs from overwriting a version or its test report.
    out.mkdir(parents=True, exist_ok=False)
    for name, value in (("model.json", model), ("manifest.json", manifest), ("report.json", report)):
        (out / name).write_bytes(canonical(value) + b"\n")
    (out / "predictions.jsonl").write_bytes(b"\n".join(canonical(row) for row in predictions) + b"\n")
    pin = hashlib.sha256((out / "manifest.json").read_bytes()).hexdigest()
    (out / "manifest.sha256").write_text(pin + "\n", encoding="ascii")
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description="D11 batch-isolated random forest training")
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--validity-days", type=int, default=180)
    parser.add_argument(
        "--allow-small", action="store_true", help="Development only; model cannot serve requests"
    )
    args = parser.parse_args(argv)
    from app.db.session import SessionLocal

    manifest = read_json(args.dataset / "manifest.json", 4 * 1024 * 1024)
    with SessionLocal() as db:
        network = network_snapshot(db, manifest["network_version"])
    report = train(
        args.dataset,
        args.out,
        network,
        seed=args.seed,
        allow_small=args.allow_small,
        validity_days=args.validity_days,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
