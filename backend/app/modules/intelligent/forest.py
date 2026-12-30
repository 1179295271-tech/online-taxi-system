"""Bounded JSON forest loading. No pickle/joblib or executable model deserialization."""

import hashlib
import json
import math
from datetime import datetime
from functools import lru_cache
from pathlib import Path

from .features import FEATURE_VERSION, FEATURES, digest, vector

MAX_ARTIFACT_BYTES = 64 * 1024 * 1024


def model_identity(manifest: dict) -> str:
    return (
        "rf-"
        + digest(
            {
                key: manifest[key]
                for key in (
                    "model_sha256",
                    "network_sha256",
                    "feature_version",
                    "historical_speed_m_s",
                    "observed_until",
                    "valid_until",
                    "synthetic",
                    "minimum_satisfied",
                )
            }
        )[:24]
    )


def read_json(path: Path, limit: int) -> dict:
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("Model artifact exceeds size limit")
    return json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


class Forest:
    def __init__(self, manifest: dict, model: dict):
        if (
            manifest["format"] != "eta-rf-json-v1"
            or manifest["feature_version"] != FEATURE_VERSION
            or manifest["features"] != list(FEATURES)
            or manifest["model_sha256"] != digest(model)
            or manifest["network_sha256"] != digest(manifest["network"])
            or manifest["model_version"] != model_identity(manifest)
            or type(manifest["synthetic"]) is not bool
            or type(manifest["minimum_satisfied"]) is not bool
        ):
            raise ValueError("Model identity, schema or digest mismatch")
        self.manifest, self.trees = manifest, model["trees"]
        if not 1 <= len(self.trees) <= 500:
            raise ValueError("Unsupported forest size")
        total = 0
        for tree in self.trees:
            count = len(tree["value"])
            total += count
            if not 1 <= count <= 100000 or total > 1500000:
                raise ValueError("Unsupported tree size")
            if any(len(tree[key]) != count for key in ("left", "right", "feature", "threshold")):
                raise ValueError("Tree arrays disagree")
            visited = set()
            stack = [(0, 0)]
            while stack:
                node, depth = stack.pop()
                if node in visited or depth > 64:
                    raise ValueError("Cyclic, shared or overly deep tree")
                visited.add(node)
                value, threshold = tree["value"][node], tree["threshold"][node]
                if not math.isfinite(value) or value < 0 or not math.isfinite(threshold):
                    raise ValueError("Invalid tree values")
                left, right = tree["left"][node], tree["right"][node]
                if left == right == -1:
                    continue
                feature = tree["feature"][node]
                if (
                    type(feature) is not int
                    or not 0 <= feature < len(FEATURES)
                    or type(left) is not int
                    or type(right) is not int
                    or not 0 <= left < count
                    or not 0 <= right < count
                ):
                    raise ValueError("Invalid split node")
                stack.extend(((left, depth + 1), (right, depth + 1)))
            if len(visited) != count:
                raise ValueError("Unreachable tree nodes")
        self.observed_until = datetime.fromisoformat(manifest["observed_until"])
        self.valid_until = datetime.fromisoformat(manifest["valid_until"])
        if (
            self.observed_until.tzinfo is None
            or self.valid_until.tzinfo is None
            or self.valid_until <= self.observed_until
        ):
            raise ValueError("Invalid model validity window")
        for segment in ("PICKUP", "SERVICE"):
            speed = manifest["historical_speed_m_s"][segment]
            if not math.isfinite(speed) or speed <= 0:
                raise ValueError("Invalid historical statistics")

    def predict_vector(self, values: list[float]) -> float:
        if len(values) != len(FEATURES) or not all(math.isfinite(v) for v in values):
            raise ValueError("Invalid feature vector")
        predictions = []
        for tree in self.trees:
            node = 0
            while tree["left"][node] != -1:
                node = (
                    tree["left"][node]
                    if values[tree["feature"][node]] <= tree["threshold"][node]
                    else tree["right"][node]
                )
            predictions.append(tree["value"][node])
        result = sum(predictions) / len(predictions)
        if not math.isfinite(result) or not 0 <= result <= 7 * 86400:
            raise ValueError("Invalid predicted duration")
        return result

    def predict(self, route, departure, segment, *, now, network_sha256: str, production: bool):
        meta = self.manifest
        if (
            route.network_version != meta["network"]["network_version"]
            or network_sha256 != meta["network_sha256"]
            or meta["minimum_satisfied"] is not True
            or (production and meta["synthetic"])
            or self.observed_until > min(now, departure)
            or self.valid_until <= max(now, departure)
        ):
            raise ValueError("Model does not apply to this prediction")
        values = vector(
            route.edge_ids,
            departure,
            segment,
            meta["network"],
            meta["historical_speed_m_s"][segment],
            distance_m=route.distance_m,
        )
        # sklearn trees compare float32 inputs, also used during training/evaluation.
        import struct

        values = [struct.unpack("f", struct.pack("f", value))[0] for value in values]
        return self.predict_vector(values)


@lru_cache(maxsize=4)
def load_cached(
    manifest_path: str, expected_sha256: str, manifest_mtime: int, model_mtime: int
) -> Forest:
    path = Path(manifest_path)
    with path.open("rb") as stream:
        raw = stream.read(4 * 1024 * 1024 + 1)
    if len(raw) > 4 * 1024 * 1024 or hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError("Manifest is not pinned to a trusted digest")
    manifest = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    return Forest(manifest, read_json(path.parent / "model.json", MAX_ARTIFACT_BYTES))


def load(path: Path, expected_sha256: str) -> Forest:
    # Fixed sibling filename; model paths inside a manifest are never followed.
    return load_cached(
        str(path.resolve()),
        expected_sha256,
        path.stat().st_mtime_ns,
        (path.parent / "model.json").stat().st_mtime_ns,
    )
