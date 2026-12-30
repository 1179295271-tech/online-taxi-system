"""D12 permission/idempotency, durable worker, common inputs and real metric reconciliation."""

import copy
import json
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
import test_d03_orders as d03
from sqlalchemy import delete, update

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.intelligent import experiment_evaluation as evaluation
from app.modules.intelligent import experiment_register, experiments, simulation, training
from app.modules.intelligent.experiment_schemas import ExperimentConfig
from app.modules.intelligent.features import canonical, digest, network_snapshot
from app.modules.intelligent.forest import load
from app.modules.intelligent.hungarian import ALGORITHM
from app.modules.intelligent.models import AlgorithmRun
from app.modules.intelligent.routing import RouteService
from app.modules.order.models import RequestDedup

actors, client = d03.actors, d03.client
URL = "/api/v1/admin/algorithm-runs"


@pytest.fixture(scope="module")
def bundle(tmp_path_factory, migrated):
    root = tmp_path_factory.mktemp("d12")
    data, model = root / "data", root / "model"
    with SessionLocal() as db:
        records = simulation.generate_trajectories(db, count=1400, seed=42)
        network = network_snapshot(db, records[0]["network_version"])
        _, graph = RouteService.load(db)
    simulation.write_dataset(records, data, seed=42, count=1400)
    training.train(data, model, network)
    entry = {
        "network_version": network["network_version"],
        "network_sha256": digest(network),
        "dataset": str(data),
        "model_manifest": str(model / "manifest.json"),
        "model_sha256": experiments.file_digest(model / "manifest.json"),
        "manifest_sha256": experiments.file_digest(data / "manifest.json"),
        "trajectories_sha256": experiments.file_digest(data / "trajectories.jsonl"),
    }
    registry = root / "registry.json"
    registry.write_bytes(canonical({"d12-test-v1": entry}))
    return {"root": root, "registry": registry, "entry": entry, "network": network, "graph": graph}


@pytest.fixture(autouse=True)
def isolated(bundle, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "experiment_registry", bundle["registry"])
    monkeypatch.setattr(settings, "private_file_root", tmp_path / "private")
    yield
    with SessionLocal.begin() as db:
        db.execute(delete(AlgorithmRun))
        db.execute(delete(RequestDedup).where(RequestDedup.action == "experiment.create"))


def post(actors, kind="ROUTING", config=None, key=None):
    return client.post(
        URL,
        headers={**actors["ADMIN"], "Idempotency-Key": key or uuid4().hex},
        json={"type": kind, "dataset_version": "d12-test-v1", "config": config or {"size": 4}},
    )


def test_admin_only_async_idempotency_filters_and_schema(actors, monkeypatch):
    def forbidden(*args):
        raise AssertionError("HTTP must not evaluate an experiment")

    monkeypatch.setattr(experiments, "calculate", forbidden)
    assert client.get(URL).status_code == 401
    for role in ("PASSENGER", "DRIVER"):
        assert client.get(URL, headers=actors[role]).status_code == 403
        assert client.post(URL, headers=actors[role], json={}).status_code == 403
    key = uuid4().hex
    response = post(actors, key=key)
    assert response.status_code == 202, response.text
    receipt = response.json()["data"]
    assert set(receipt) == {"run_id", "status"} and receipt["status"] == "CREATED"
    assert post(actors, key=key).json()["data"] == receipt
    assert post(actors, kind="DISPATCH", key=key).status_code == 409
    details = client.get(URL + "/" + receipt["run_id"], headers=actors["ADMIN"])
    assert details.status_code == 200, details.text
    body = details.json()["data"]
    assert body["metrics"] is None and body["versions"]["network_sha256"]
    assert "trusted" not in details.text and str(settings.experiment_registry) not in details.text
    assert client.get(URL + "/" + receipt["run_id"], headers=actors["PASSENGER"]).status_code == 403
    assert (
        client.get(URL, headers=actors["ADMIN"], params={"type": "ROUTING", "status": "CREATED"}).json()[
            "data"
        ]["total"]
        == 1
    )
    assert (
        client.get(URL, headers=actors["ADMIN"], params={"status": "FAILED"}).json()["data"]["total"]
        == 0
    )
    for params in ({"status": "bad"}, {"type": "bad"}, {"page_size": 101}, {"page": 0}):
        assert client.get(URL, headers=actors["ADMIN"], params=params).status_code == 422
    assert client.get(URL + "/999999", headers=actors["ADMIN"]).status_code == 404
    assert client.get(URL + "/18446744073709551615", headers=actors["ADMIN"]).status_code == 404


@pytest.mark.parametrize(
    "config",
    [
        {"seeds": [42] * 10},
        {"seeds": list(range(9))},
        {"seeds": [-1] + list(range(9))},
        {"size": 201},
        {"model_path": "C:/private"},
        {"performance_repeats": 29},
        {"route_samples": 99},
    ],
)
def test_invalid_configuration(actors, config):
    assert post(actors, config=config).status_code == 422


def test_unconfigured_and_unknown_registry(actors, monkeypatch):
    monkeypatch.setattr(settings, "experiment_registry", None)
    assert post(actors).status_code == 503
    monkeypatch.setattr(settings, "experiment_registry", settings.private_file_root / "missing.json")
    assert post(actors).status_code == 503


def test_unknown_dataset_and_network_pin(actors, bundle, monkeypatch, tmp_path):
    registry = tmp_path / "registry.json"
    registry.write_bytes(canonical({"d12-test-v1": {**bundle["entry"], "network_sha256": "0" * 64}}))
    monkeypatch.setattr(settings, "experiment_registry", registry)
    assert post(actors).status_code == 422
    response = client.post(
        URL,
        headers={**actors["ADMIN"], "Idempotency-Key": uuid4().hex},
        json={"type": "ROUTING", "dataset_version": "unknown"},
    )
    assert response.status_code == 422


def test_registration_validates_pins_and_immutable_versions(bundle, tmp_path):
    from pathlib import Path

    entry = bundle["entry"]
    registry = tmp_path / "approved.json"
    args = {
        "version": "approved-v1",
        "dataset": Path(entry["dataset"]),
        "model_manifest": Path(entry["model_manifest"]),
        "model_sha256": entry["model_sha256"],
        "registry": registry,
    }
    experiment_register.register(**args)
    before = registry.read_bytes()
    experiment_register.register(**args)
    assert registry.read_bytes() == before
    with pytest.raises(ValueError):
        experiment_register.register(**{**args, "model_sha256": "0" * 64})
    changed = json.loads(before)
    changed["approved-v1"]["network_version"] = "another"
    registry.write_bytes(canonical(changed))
    with pytest.raises(ValueError, match="immutable"):
        experiment_register.register(**args)


def test_operator_marks_interrupted_run_without_retrying(actors):
    identity = post(actors).json()["data"]["run_id"]
    with SessionLocal.begin() as db:
        db.execute(update(AlgorithmRun).where(AlgorithmRun.id == int(identity)).values(status="RUNNING"))
    experiments.main(["--fail-interrupted", identity])
    result = client.get(URL + "/" + identity, headers=actors["ADMIN"]).json()["data"]
    assert result["status"] == "FAILED" and result["failure_code"] == "WORKER_INTERRUPTED"
    assert experiments.run_next() is None


def test_worker_routing_artifacts_pagination_and_tampering(actors):
    identity = post(actors).json()["data"]["run_id"]
    assert experiments.run_next() == identity
    assert experiments.run_next() is None
    response = client.get(URL + "/" + identity, headers=actors["ADMIN"])
    assert response.status_code == 200, response.text
    result = response.json()["data"]
    assert result["status"] == "SUCCEEDED" and result["started_at"] and result["ended_at"]
    assert result["metrics"]["routing"]["count"] == result["metrics"]["routing"]["correct_count"] == 100
    params = {"artifact": "routes.jsonl", "offset": 3, "limit": 2}
    rows = client.get(URL + "/" + identity, headers=actors["ADMIN"], params=params).json()["data"]
    assert len(rows["rows"]) == 2 and rows["total_rows"] == 100 and rows["rows"][0]["sample"] == 3
    assert (
        client.get(
            URL + "/" + identity, headers=actors["ADMIN"], params={"artifact": "unknown.jsonl"}
        ).status_code
        == 404
    )
    assert (
        client.get(
            URL + "/" + identity, headers=actors["ADMIN"], params={"artifact": "../secret.jsonl"}
        ).status_code
        == 422
    )
    path = experiments.artifact_root() / identity / "routes.jsonl"
    path.write_bytes(path.read_bytes() + b"{}\n")
    assert client.get(URL + "/" + identity, headers=actors["ADMIN"], params=params).status_code == 503


def test_failed_worker_and_no_reexecution(actors, monkeypatch):
    identity = post(actors).json()["data"]["run_id"]

    def fail(*args):
        raise OSError("private local path must not be sent to the client")

    monkeypatch.setattr(experiments, "calculate", fail)
    assert experiments.run_next() == identity
    response = client.get(URL + "/" + identity, headers=actors["ADMIN"])
    assert response.json()["data"]["status"] == "FAILED"
    assert response.json()["data"]["failure_code"] == "EXPERIMENT_EXECUTION_FAILED"
    assert "private local path" not in response.text
    assert experiments.run_next() is None


def test_competing_workers_claim_once(actors, monkeypatch):
    identity = post(actors).json()["data"]["run_id"]
    from threading import Event

    entered, release = Event(), Event()

    def calculate(run, db):
        entered.set()
        assert release.wait(10)
        return {"metrics": {}, "artifacts": []}, identity

    monkeypatch.setattr(experiments, "calculate", calculate)
    with ThreadPoolExecutor(max_workers=2) as pool:
        future = pool.submit(experiments.run_next)
        assert entered.wait(10)
        assert experiments.run_next() is None
        release.set()
        assert future.result(timeout=10) == identity


def test_common_random_inputs_reproducible_and_metrics_reconcile(bundle):
    config = ExperimentConfig(size=4)
    result, rows = evaluation.evaluate_dispatch(bundle["graph"], bundle["network"], config)
    assert len(rows) == 3 * 10 * 2 * 4
    for scenario in evaluation.SCENARIOS:
        for seed in config.seeds:
            selected = [r for r in rows if r["scenario"] == scenario and r["seed"] == seed]
            assert len({r["input_sha256"] for r in selected}) == 1
        for strategy in (evaluation.GREEDY, ALGORITHM):
            selected = [r for r in rows if r["scenario"] == scenario and r["strategy"] == strategy]
            assert result["scenarios"][scenario]["strategies"][strategy] == evaluation.dispatch_summary(
                selected
            )
    one = evaluation.dispatch_trial(bundle["graph"], bundle["network"], "PEAK", 42, 4, ALGORITHM)
    assert one == evaluation.dispatch_trial(bundle["graph"], bundle["network"], "PEAK", 42, 4, ALGORITHM)
    orders, drivers = evaluation.simulate_inputs(bundle["graph"], "UNEVEN", 42, 4)
    for driver in drivers:
        reachable = bundle["graph"].tree_from(driver.position.node_id)[0]
        assert all(order["origin"] in reachable for order in orders)
    assert evaluation.dispatch_summary([])["empty_mileage_ratio"] is None


def test_eta_same_test_rows_baseline_zero_labels_fallback_and_no_training(bundle, monkeypatch):
    entry = bundle["entry"]
    from pathlib import Path

    splits, metadata = training.load_dataset(Path(entry["dataset"]))
    forest = load(Path(entry["model_manifest"]), entry["model_sha256"])

    def forbidden(*args, **kwargs):
        raise AssertionError("D12 must not train/refit")

    monkeypatch.setattr(training, "train", forbidden)
    result, rows = evaluation.evaluate_eta(splits, metadata, forest, bundle["network"])
    assert len(rows) == 210 and result["training_performed"] is False
    for segment in ("PICKUP", "SERVICE"):
        group = result["segments"][segment]
        assert group["rf"]["failure_count"] == 0 and group["fallback_count"] == 0
    altered = copy.deepcopy(metadata)
    altered["manifest_sha256"] = "0" * 64
    with pytest.raises(ValueError, match="locked independent"):
        evaluation.evaluate_eta(splits, altered, forest, bundle["network"])

    def broken(*args, **kwargs):
        raise ValueError("RF unavailable")

    monkeypatch.setattr(forest, "predict", broken)
    result, rows = evaluation.evaluate_eta(splits, metadata, forest, bundle["network"])
    assert all(r["fallback"] and r["served_duration_s"] == r["historical_duration_s"] for r in rows)
    assert result["segments"]["PICKUP"]["rf"]["failure_count"] == 105
    assert not result["segments"]["PICKUP"]["target_met"]
    score = training.metrics([0, 60, 120], [10, 120, None])
    assert score["zero_label_count"] == 1 and score["positive_label_count"] == 1
    assert score["failure_count"] == 1 and score["mape_percent"] == 100


def test_eta_worker_and_pinned_input_change(actors, bundle):
    identity = post(actors, kind="ETA").json()["data"]["run_id"]
    assert experiments.run_next() == identity
    details = client.get(URL + "/" + identity, headers=actors["ADMIN"]).json()["data"]
    assert details["status"] == "SUCCEEDED" and details["metrics"]["eta"]["test_count"] == 210
    identity = post(actors, kind="ETA").json()["data"]["run_id"]
    with SessionLocal.begin() as db:
        run = db.get(AlgorithmRun, int(identity))
        config = copy.deepcopy(run.config_json)
        config["trusted"]["trajectories_sha256"] = "0" * 64
        db.execute(update(AlgorithmRun).where(AlgorithmRun.id == run.id).values(config_json=config))
    assert experiments.run_next() == identity
    assert client.get(URL + "/" + identity, headers=actors["ADMIN"]).json()["data"]["status"] == "FAILED"


def test_full_worker_includes_full_round_performance(actors):
    identity = post(actors, kind="FULL", config={"size": 4, "performance_size": 4}).json()["data"][
        "run_id"
    ]
    assert experiments.run_next() == identity
    response = client.get(URL + "/" + identity, headers=actors["ADMIN"])
    details = response.json()["data"]
    assert details["status"] == "SUCCEEDED", response.text
    assert set(details["metrics"]) == {"eta", "dispatch", "routing", "dispatch_performance"}
    performance = details["metrics"]["dispatch_performance"]
    assert performance["repeats"] == 30 and "commit" in performance["milliseconds"]
    assert {r["name"] for r in details["artifacts"]} == {
        "dispatch.jsonl",
        "eta-predictions.jsonl",
        "routes.jsonl",
        "performance.jsonl",
        "report.json",
    }
