"""D11 batch isolation, reproducibility, JSON model validation and real ETA consumers."""

import copy
import hashlib
import json
from datetime import UTC, datetime, timedelta

import pytest
import test_d03_orders as d03
import test_d04_trip as d04
from sqlalchemy import select

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.intelligent import eta, simulation, training
from app.modules.intelligent.features import canonical, digest, network_snapshot, vector
from app.modules.intelligent.forest import Forest, load_cached, model_identity
from app.modules.intelligent.models import RoadEdge, RouteQuote
from app.modules.intelligent.routing import RouteService
from app.modules.intelligent.schemas import SegmentType

actors, clock = d03.actors, d04.clock
NOW = datetime(2027, 1, 13, 8, tzinfo=UTC)


@pytest.fixture(scope="module")
def trained(tmp_path_factory, migrated):
    root = tmp_path_factory.mktemp("d11")
    with SessionLocal() as db:
        records = simulation.generate_trajectories(db, count=1400, seed=42)
        network = network_snapshot(db, records[0]["network_version"])
        _, routing = RouteService.load(db)
        first = records[0]
        edge = routing.edges[first["edge_ids"][0]]
        last = routing.edges[first["edge_ids"][-1]]
        route = routing.shortest_path(network["network_version"], edge.source, last.target)
    data = root / "dataset"
    simulation.write_dataset(records, data, seed=42, count=1400)
    out = root / "model"
    report = training.train(data, out, network)
    manifest = json.loads((out / "manifest.json").read_text("utf8"))
    return {
        "root": root,
        "data": data,
        "out": out,
        "records": records,
        "network": network,
        "route": route,
        "report": report,
        "manifest": manifest,
    }


@pytest.fixture
def enabled(trained, monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW if tz else NOW.replace(tzinfo=None)

    monkeypatch.setattr(eta, "datetime", Clock)
    monkeypatch.setattr(settings, "eta_model_manifest", trained["out"] / "manifest.json")
    monkeypatch.setattr(
        settings,
        "eta_model_sha256",
        (trained["out"] / "manifest.sha256").read_text(encoding="utf8").strip(),
    )
    load_cached.cache_clear()
    yield
    load_cached.cache_clear()


def service(trained, basis=None):
    return eta.EtaService(
        trained["network"]["network_version"], basis, network_sha256=digest(trained["network"])
    )


def historical():
    return eta.HistoricalBasis(
        version="test-history",
        source="test-only",
        synthetic=True,
        sample_count=10,
        observed_until=NOW - timedelta(days=10),
        valid_until=NOW + timedelta(days=10),
        distance_m="1000",
        duration_s="100",
    )


def test_full_training_manifest_metrics_and_splits(trained):
    manifest, report = trained["manifest"], trained["report"]
    assert manifest["minimum_satisfied"] and manifest["synthetic"]
    assert report["test_evaluations"] == 1 and report["fit_split"] == "train"
    membership = [set(manifest["split_membership"][key]) for key in training.SPLITS]
    assert (
        not membership[0] & membership[1]
        and not membership[0] & membership[2]
        and not membership[1] & membership[2]
    )
    assert manifest["dataset"]["counts"] == {"train": 980, "validation": 210, "test": 210}
    assert len(manifest["validation_candidates"]) == 3
    assert manifest["selected_parameters"] in training.PARAMETERS
    assert manifest["model_version"] == model_identity(manifest)
    assert set(manifest["code_sha256"]) == {"training.py", "features.py", "forest.py", "simulation.py"}
    for segment in ("PICKUP", "SERVICE"):
        result = report["segments"][segment]
        assert result["rf"]["count"] == 105 and result["fallback_count"] == 0
        assert result["rf"]["failure_count"] == 0
        assert result["rf"]["mae_minutes"] >= 0 and result["historical"]["mae_minutes"] >= 0
    assert len((trained["out"] / "predictions.jsonl").read_text(encoding="utf8").splitlines()) == 210
    with pytest.raises(ValueError, match="already exists"):
        training.train(trained["data"], trained["out"], trained["network"])


def test_repeated_training_same_seed_has_identical_model_and_predictions(trained):
    other = trained["root"] / "repeat"
    training.train(trained["data"], other, trained["network"])
    for name in ("model.json", "manifest.json", "predictions.jsonl"):
        assert (other / name).read_bytes() == (trained["out"] / name).read_bytes()


def altered_dataset(trained, tmp_path, change):
    data = tmp_path / "changed"
    data.mkdir()
    manifest = json.loads((trained["data"] / "manifest.json").read_text(encoding="utf8"))
    records = copy.deepcopy(trained["records"])
    change(records, manifest)
    (data / "manifest.json").write_bytes(canonical(manifest))
    (data / "trajectories.jsonl").write_bytes(b"\n".join(canonical(s) for s in records) + b"\n")
    return data


@pytest.mark.parametrize("case", ["trajectory", "batch", "date", "count", "network", "sample_date"])
def test_split_leakage_and_inconsistent_manifest_rejected(trained, tmp_path, case):
    def change(records, manifest):
        if case == "trajectory":
            records[-1]["trajectory_id"] = records[0]["trajectory_id"]
        elif case == "batch":
            manifest["batches"][-1]["batch_id"] = manifest["batches"][0]["batch_id"]
        elif case == "date":
            manifest["batches"][-1]["date"] = manifest["batches"][0]["date"]
        elif case == "count":
            manifest["splits"]["train"] += 1
        elif case == "network":
            records[-1]["network_version"] = "other"
        else:
            records[-1]["batch_id"] = records[0]["batch_id"]

    with pytest.raises(ValueError):
        training.load_dataset(altered_dataset(trained, tmp_path, change))


def test_small_fixture_requires_explicit_development_mode(tmp_path):
    with SessionLocal() as db:
        records = simulation.generate_trajectories(db, count=60, seed=42)
    simulation.write_dataset(records, tmp_path, seed=42, count=60)
    with pytest.raises(ValueError, match=">=1000"):
        training.load_dataset(tmp_path)
    _, meta = training.load_dataset(tmp_path, allow_small=True)
    assert not meta["minimum_satisfied"]


def test_heldout_labels_never_fit_statistics_features_or_selected_model(trained, tmp_path):
    def change(records, manifest):
        for sample in records:
            if simulation.split_of_batch(sample["batch_id"]) == "test":
                sample["actual_duration_s"] += 300
                sample["arrived_at"] = (
                    datetime.fromisoformat(sample["departure_at"])
                    + timedelta(seconds=sample["actual_duration_s"])
                ).isoformat()

    data = altered_dataset(trained, tmp_path, change)
    out = tmp_path / "model"
    training.train(data, out, trained["network"])
    changed = json.loads((out / "manifest.json").read_text(encoding="utf8"))
    assert changed["selected_parameters"] == trained["manifest"]["selected_parameters"]
    assert changed["historical_speed_m_s"] == trained["manifest"]["historical_speed_m_s"]
    assert (out / "model.json").read_bytes() == (trained["out"] / "model.json").read_bytes()
    assert (
        json.loads((out / "report.json").read_text(encoding="utf8"))["segments"]
        != trained["report"]["segments"]
    )


def test_feature_timezones_static_route_and_no_label_features(trained):
    route, network = trained["route"], trained["network"]
    values = vector(route.edge_ids, NOW, "SERVICE", network, 5.0)
    assert values == vector(
        route.edge_ids,
        NOW.astimezone(datetime.fromisoformat("2027-01-01T00:00:00+08:00").tzinfo),
        "SERVICE",
        network,
        5.0,
    )
    assert values[0] == route.distance_m and values[1] == 16
    assert values[-1] == 1 and vector(route.edge_ids, NOW, "PICKUP", network, 5.0)[-1] == 0
    with pytest.raises(ValueError):
        vector(route.edge_ids, NOW.replace(tzinfo=None), "SERVICE", network, 5.0)
    with pytest.raises(ValueError):
        vector(route.edge_ids, NOW, "SERVICE", network, 5.0, distance_m=1)
    assert not any("actual" in name or "arrived" in name for name in training.FEATURES)


def test_rf_segments_and_pickup_does_not_accumulate_service_arrival(trained, enabled):
    instance = service(trained)
    pickup = instance.predict(trained["route"], NOW, SegmentType.PICKUP)
    service_eta = instance.predict(trained["route"], NOW, SegmentType.SERVICE)
    assert pickup.method == service_eta.method == "RF"
    assert pickup.model_version == service_eta.model_version == trained["manifest"]["model_version"]
    assert service_eta.estimated_arrival_at == NOW + timedelta(seconds=service_eta.duration_s)
    assert pickup.segment_type == "PICKUP" and service_eta.segment_type == "SERVICE"


@pytest.mark.parametrize(
    "case", ["missing", "pin", "corrupt", "expired", "future", "network", "small", "production"]
)
def test_missing_or_inapplicable_model_falls_back(trained, enabled, tmp_path, monkeypatch, case):
    if case == "missing":
        monkeypatch.setattr(settings, "eta_model_manifest", tmp_path / "missing.json")
    elif case == "pin":
        monkeypatch.setattr(settings, "eta_model_sha256", "0" * 64)
    elif case == "production":
        monkeypatch.setattr(settings, "app_env", "production")
    else:
        manifest = copy.deepcopy(trained["manifest"])
        if case == "expired":
            manifest["valid_until"] = (NOW - timedelta(seconds=1)).isoformat()
        elif case == "future":
            manifest["observed_until"] = (NOW + timedelta(days=1)).isoformat()
        elif case == "small":
            manifest["minimum_satisfied"] = False
        elif case == "network":
            manifest["network"]["source"] = "changed"
            manifest["network_sha256"] = digest(manifest["network"])
        manifest["model_version"] = model_identity(manifest)
        raw = canonical(manifest)
        (tmp_path / "manifest.json").write_bytes(raw)
        (tmp_path / "model.json").write_bytes(
            b"not-json" if case == "corrupt" else (trained["out"] / "model.json").read_bytes()
        )
        monkeypatch.setattr(settings, "eta_model_manifest", tmp_path / "manifest.json")
        monkeypatch.setattr(settings, "eta_model_sha256", hashlib.sha256(raw).hexdigest())
    response = service(trained, historical()).predict(trained["route"], NOW, SegmentType.SERVICE)
    assert response.method == "HISTORICAL" and response.model_version is None
    unavailable = service(trained).predict(trained["route"], NOW, SegmentType.PICKUP)
    assert unavailable.method == "UNAVAILABLE" and unavailable.duration_s is None


@pytest.mark.parametrize("prediction", [float("nan"), float("inf"), -1.0])
def test_invalid_rf_output_uses_history(trained, enabled, monkeypatch, prediction):
    monkeypatch.setattr(Forest, "predict", lambda *args, **kwargs: prediction)
    assert (
        service(trained, historical()).predict(trained["route"], NOW, SegmentType.SERVICE).method
        == "HISTORICAL"
    )


@pytest.mark.parametrize("case", ["cycle", "feature", "nan", "negative", "digest"])
def test_json_tree_structure_and_digest_validation(trained, case):
    model = json.loads((trained["out"] / "model.json").read_text(encoding="utf8"))
    manifest = copy.deepcopy(trained["manifest"])
    if case == "cycle":
        model["trees"][0]["left"][0] = 0
    elif case == "feature":
        model["trees"][0]["feature"][0] = 1000
    elif case == "nan":
        model["trees"][0]["value"][0] = float("nan")
    elif case == "negative":
        model["trees"][0]["value"][0] = -1
    if case != "digest" and case != "nan":
        manifest["model_sha256"] = digest(model)
        manifest["model_version"] = model_identity(manifest)
    elif case == "digest":
        manifest["model_sha256"] = "0" * 64
    with pytest.raises(ValueError):
        Forest(manifest, model)


def test_metrics_zero_labels_failed_predictions_and_units():
    result = training.metrics([0, 60, 120, 60], [0, 120, None, float("nan")])
    assert result["failure_count"] == 2 and result["zero_label_count"] == 1
    assert result["mae_minutes"] == 0.5 and result["mape_percent"] == 100
    assert training.metrics([0], [0])["mape_percent"] is None
    with pytest.raises(ValueError):
        training.metrics([1], [])


def test_quote_persists_rf_version_and_live_network_change_falls_back(actors, trained, enabled):
    response = d03.quote(actors, departure=NOW.isoformat())
    assert response["service_eta"]["method"] == "RF" and response["simulated"]
    with SessionLocal() as db:
        row = db.get(RouteQuote, int(response["quote_id"]))
        assert (
            row.model_version
            == response["service_eta"]["model_version"]
            == trained["manifest"]["model_version"]
        )
        edge = db.scalar(select(RoadEdge).order_by(RoadEdge.id))
        identity, previous = edge.id, edge.signal_count
    try:
        with SessionLocal.begin() as db:
            db.get(RoadEdge, identity).signal_count += 1
        assert d03.quote(actors, departure=NOW.isoformat())["service_eta"]["method"] == "HISTORICAL"
    finally:
        with SessionLocal.begin() as db:
            db.get(RoadEdge, identity).signal_count = previous


def test_start_refreshes_rf_service_eta(actors, clock, trained, enabled):
    order = d03.create(actors).json()["data"]
    response = d03.command(actors, order, "accept")
    assert response.status_code == 200, response.text
    clock[0] = NOW.replace(tzinfo=None)
    arrived = d04.step(actors, response.json()["data"], "arrive")
    assert arrived.status_code == 200, arrived.text
    started = d04.step(actors, arrived.json()["data"], "start")
    assert started.status_code == 200, started.text
    result = started.json()["data"]
    assert result["service_eta"]["method"] == "RF" and result["status"] == "IN_TRIP"
    assert datetime.fromisoformat(result["estimated_end_at"]) == datetime.fromisoformat(
        result["service_eta"]["estimated_arrival_at"]
    )


def test_dispatch_persists_rf_pickup_and_discards_changed_model(actors, trained, enabled, monkeypatch):
    from app.modules.driver.models import DriverLocation
    from app.modules.order.dispatch import DispatchService
    from app.modules.order.models import DispatchOffer, RideOrder

    order = d03.create(actors).json()["data"]
    with SessionLocal.begin() as db:
        row = db.get(RideOrder, int(order["id"]))
        row.accept_deadline = NOW.replace(tzinfo=None) + timedelta(minutes=5)
        row.estimated_end_at = NOW.replace(tzinfo=None) + timedelta(minutes=10)
        location = db.get(DriverLocation, actors["ids"][2])
        previous = (
            None
            if location is None
            else {
                key: getattr(location, key)
                for key in (
                    "driver_id",
                    "longitude",
                    "latitude",
                    "coord_system",
                    "collected_at",
                    "received_at",
                    "source",
                )
            }
        )
        if location:
            db.delete(location)
            db.flush()
        db.add(
            DriverLocation(
                driver_id=actors["ids"][2],
                longitude="117.104",
                latitude="39.1",
                coord_system="GCJ02",
                source="SIMULATED",
                collected_at=NOW.replace(tzinfo=None),
                received_at=NOW.replace(tzinfo=None),
            )
        )
    try:
        with SessionLocal() as db:
            plan = DispatchService.propose(db, NOW)
        assert len(plan.suggestions) == 1
        pair = plan.suggestions[0].pair
        assert pair.pickup_eta.method == "RF" and pair.pickup_eta.segment_type == "PICKUP"
        assert pair.pickup_eta.model_version == trained["manifest"]["model_version"]
        pin = settings.eta_model_sha256
        monkeypatch.setattr(settings, "eta_model_sha256", "0" * 64)
        with SessionLocal() as db:
            assert DispatchService.commit(db, plan, lambda: NOW) == []
        monkeypatch.setattr(settings, "eta_model_sha256", pin)
        with SessionLocal() as db:
            assert DispatchService.commit(db, plan, lambda: NOW) == [
                {"order_id": order["id"], "event": "OFFER"}
            ]
        with SessionLocal() as db:
            offer = db.scalar(select(DispatchOffer).filter_by(order_id=int(order["id"])))
            assert offer.cost_json["eta_method"] == "RF"
            assert offer.cost_json["model_version"] == pair.pickup_eta.model_version
            assert offer.cost_json["model_valid_until"] == trained["manifest"]["valid_until"]
            assert offer.cost_json["historical_basis_version"] is None
    finally:
        with SessionLocal.begin() as db:
            db.execute(
                __import__("sqlalchemy")
                .delete(DriverLocation)
                .where(DriverLocation.driver_id == actors["ids"][2])
            )
            if previous:
                db.add(DriverLocation(**previous))
