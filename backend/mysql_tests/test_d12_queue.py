"""D12 queue/dedup races on real independent MySQL 8.4 connections."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from sqlalchemy import delete, func, select

from app.core.config import settings
from app.modules.auth.models import UserAccount
from app.modules.intelligent import experiments
from app.modules.intelligent.experiment_schemas import CreateExperiment, ExperimentType
from app.modules.intelligent.features import canonical
from app.modules.intelligent.models import AlgorithmRun
from app.modules.order.models import RequestDedup


@pytest.fixture
def queue(environment, monkeypatch, tmp_path):
    factory, _ = environment
    registry = tmp_path / "registry.json"
    registry.write_bytes(canonical({"queue-test-v1": {"network_version": "campus-demo-v1"}}))
    monkeypatch.setattr(settings, "experiment_registry", registry)
    monkeypatch.setattr(experiments, "SessionLocal", factory)
    with factory() as db:
        admin = db.scalar(select(UserAccount.id).where(UserAccount.role == "ADMIN"))
    yield factory, admin
    with factory.begin() as db:
        db.execute(delete(AlgorithmRun))
        db.execute(delete(RequestDedup).where(RequestDedup.action == "experiment.create"))


def test_concurrent_same_key_creates_one_run(queue):
    factory, admin = queue
    barrier = Barrier(8)

    def creating(_):
        barrier.wait(timeout=15)
        with factory() as db:
            return experiments.create(
                db,
                admin,
                CreateExperiment(type="ROUTING", dataset_version="queue-test-v1"),
                "d12-mysql-same-key",
            ).run_id

    with ThreadPoolExecutor(max_workers=8) as pool:
        identities = list(pool.map(creating, range(8)))
    assert len(set(identities)) == 1
    with factory() as db:
        assert db.scalar(select(func.count(AlgorithmRun.id))) == 1


def test_all_experiment_types_fit_existing_mysql_schema(queue):
    factory, _ = queue
    with factory.begin() as db:
        for kind in ExperimentType:
            db.add(
                AlgorithmRun(
                    run_type=kind.value,
                    dataset_version="queue-test-v1",
                    config_json={},
                    status="CREATED",
                )
            )
    with factory() as db:
        assert set(db.scalars(select(AlgorithmRun.run_type))) == {kind.value for kind in ExperimentType}


def test_simultaneous_workers_execute_once(queue, monkeypatch):
    factory, admin = queue
    with factory() as db:
        identity = experiments.create(
            db,
            admin,
            CreateExperiment(type="ROUTING", dataset_version="queue-test-v1"),
            "d12-mysql-workers",
        ).run_id
    entered, release = Event(), Event()
    barrier = Barrier(8)
    calls = []

    def calculate(run, db):
        calls.append(run.id)
        entered.set()
        assert release.wait(20)
        return {"metrics": {}, "artifacts": []}, identity

    def worker(_):
        barrier.wait(timeout=15)
        return experiments.run_next()

    monkeypatch.setattr(experiments, "calculate", calculate)
    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = [pool.submit(worker, i) for i in range(8)]
        assert entered.wait(15)
        release.set()
        results = [f.result(timeout=20) for f in futures]
    assert results.count(identity) == 1 and len(calls) == 1
    with factory() as db:
        row = db.get(AlgorithmRun, int(identity))
        assert row.status == "SUCCEEDED" and row.ended_at is not None
