"""Operator CLI for approving a locked D11 dataset/model in D12's local registry."""

import argparse
import re
from pathlib import Path

from app.db.session import SessionLocal

from .experiments import file_digest
from .features import canonical, digest, network_snapshot
from .forest import load, read_json
from .training import load_dataset


def register(version: str, dataset: Path, model_manifest: Path, model_sha256: str, registry: Path):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}", version):
        raise ValueError("Invalid dataset version")
    splits, metadata = load_dataset(dataset)
    model = load(model_manifest, model_sha256)
    with SessionLocal() as db:
        snapshot = network_snapshot(db, metadata["network_version"])
    # Validation uses the same locked membership and provenance checks as the worker.
    # Prediction rows are not consumed here; registration does not fit or select a model.
    if (
        model.manifest["dataset"]["manifest_sha256"] != metadata["manifest_sha256"]
        or model.manifest["dataset"]["trajectories_sha256"] != metadata["trajectories_sha256"]
        or model.manifest["network_sha256"] != digest(snapshot)
        or any(
            [s.trajectory_id for s in splits[key]] != model.manifest["split_membership"][key]
            for key in splits
        )
    ):
        raise ValueError("Dataset/model/network differ from the locked training artifacts")
    entry = {
        "network_version": metadata["network_version"],
        "network_sha256": digest(snapshot),
        "dataset": str(dataset.resolve()),
        "model_manifest": str(model_manifest.resolve()),
        "model_sha256": model_sha256,
        "manifest_sha256": file_digest(dataset / "manifest.json"),
        "trajectories_sha256": file_digest(dataset / "trajectories.jsonl"),
    }
    entries = read_json(registry, 1024 * 1024) if registry.exists() else {}
    if version in entries and entries[version] != entry:
        raise ValueError("Registered versions are immutable; use a new version")
    entries[version] = entry
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_bytes(canonical(entries) + b"\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Approve a local D11 bundle for D12 offline evaluation")
    parser.add_argument("--version", required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--model-manifest", type=Path, required=True)
    parser.add_argument("--model-sha256", required=True, help="Reviewed D11 manifest SHA-256")
    parser.add_argument("--registry", type=Path, required=True)
    args = parser.parse_args(argv)
    register(**vars(args))
    print("Registered", args.version)


if __name__ == "__main__":
    main()
