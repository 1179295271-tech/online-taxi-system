"""D09 handoff through D03 orders and C04 locations, including changes between phases."""

from datetime import timedelta

import pytest
import test_d03_orders as d03
import test_d06_scheduling as d06
from sqlalchemy import create_engine, event, select
from sqlalchemy.orm import Session

from app.db.base import metadata
from app.db.session import SessionLocal
from app.modules.driver.models import DriverLocation, DriverProfile
from app.modules.intelligent.dispatch_benchmark import NOW, _fixture, measure
from app.modules.intelligent.eta import EtaService
from app.modules.intelligent.hungarian import ALGORITHM, WEIGHT_VERSION
from app.modules.intelligent.routing import RouteService
from app.modules.intelligent.schemas import DispatchResult
from app.modules.order.dispatch import DispatchService
from app.modules.order.models import DispatchOffer, OrderStatusLog, OutboxEvent, RideOrder

actors = d03.actors
clock = d06.clock
dispatch_actors = d06.dispatch_actors


def propose(clock):
    with SessionLocal() as db:
        plan = DispatchService.propose(db, clock[0])
        assert not db.new and not db.dirty
        db.commit()
        return plan


def commit(plan, clock):
    with SessionLocal() as db:
        return DispatchService.commit(db, plan, lambda: clock[0])


def test_single_source_snapshot_capacity_commit_and_replay(dispatch_actors, clock, monkeypatch):
    assert propose(clock).result.matches == []
    first = d03.create(dispatch_actors).json()["data"]
    second = d03.create(dispatch_actors, owner="OTHER").json()["data"]
    trees = []
    original = RouteService.tree_from

    def tree(self, source):
        trees.append(source)
        return original(self, source)

    monkeypatch.setattr(RouteService, "tree_from", tree)
    plan = propose(clock)
    assert len(trees) == 1
    result = DispatchResult.model_validate_json(plan.result.model_dump_json())
    assert result.algorithm_version == ALGORITHM
    (pair,) = result.matches
    assert pair.order_id == first["id"] and pair.driver_id == str(dispatch_actors["ids"][2])
    assert pair.pickup_route.distance_m == pair.pickup_eta.duration_s == 0
    assert pair.pickup_eta.segment_type == "PICKUP"
    (wait,) = result.unmatched
    assert wait.order_id == second["id"] and wait.reason == "WAIT_CAPACITY"
    assert d06.detail(dispatch_actors, first)["status"] == "DISPATCHING"
    assert commit(plan, clock) == [{"order_id": first["id"], "event": "OFFER"}]
    assert commit(plan, clock) == []
    assert plan.retry_reason == "SNAPSHOT_CHANGED"
    with SessionLocal() as db:
        offer = db.scalars(select(DispatchOffer)).one()
        assert offer.status == "PENDING" and offer.deadline == clock[0] + timedelta(seconds=30)
        assert db.get(DriverProfile, offer.driver_id).pending_offer_id == offer.id
        assert offer.algorithm_version == ALGORITHM
        audit = offer.cost_json
        assert audit["weight_version"] == WEIGHT_VERSION
        assert audit["network_version"] == pair.pickup_route.network_version
        assert audit["simulated"] and audit["historical_basis_version"]
        assert audit["load_s"] == audit["pickup_m"] == audit["pickup_s"] == 0
        assert audit["eta_method"] == "HISTORICAL" and audit["cost"] == pair.cost
        for model in (OrderStatusLog, OutboxEvent):
            key = db.scalars(select(model.event_key).where(model.event_key.like("%:OFFER"))).one()
            assert key == f"order:{first['id']}:2:OFFER"


@pytest.mark.parametrize("action", ["accept", "cancel"])
def test_human_command_wins(dispatch_actors, clock, action):
    order = d03.create(dispatch_actors).json()["data"]
    plan = propose(clock)
    assert len(plan.suggestions) == 1
    args = {} if action == "accept" else {"reason": "另有安排"}
    response = d03.command(dispatch_actors, order, action, **args)
    assert response.status_code == 200, response.text
    assert commit(plan, clock) == []
    with SessionLocal() as db:
        row = db.get(RideOrder, int(order["id"]))
        assert row.status == ("ACCEPTED" if action == "accept" else "CANCELLED")
        assert row.version == 2
        driver = db.get(DriverProfile, dispatch_actors["ids"][2])
        assert driver.busy_order_id == (row.id if action == "accept" else None)
        assert driver.pending_offer_id is None and db.scalar(select(DispatchOffer)) is None


@pytest.mark.parametrize("change", ["order_version", "driver_version", "movement", "age", "offline"])
def test_stale_winner_is_discarded(dispatch_actors, clock, change):
    order = d03.create(dispatch_actors).json()["data"]
    driver_id = dispatch_actors["ids"][2]
    plan = propose(clock)
    assert plan.suggestions
    with SessionLocal.begin() as db:
        if change == "order_version":
            db.get(RideOrder, int(order["id"])).version += 1
        elif change == "driver_version":
            db.get(DriverProfile, driver_id).version += 1
        elif change == "movement":
            db.get(DriverLocation, driver_id).longitude = "117.104"
        elif change == "offline":
            db.get(DriverProfile, driver_id).online = False
        else:
            clock[0] += timedelta(seconds=15)
            assert propose(clock).suggestions
            clock[0] += timedelta(microseconds=1)
            assert propose(clock).result.unmatched[0].reason == "NO_ELIGIBLE_DRIVER"
    assert commit(plan, clock) == []
    assert plan.retry_reason == "SNAPSHOT_CHANGED"
    assert d06.detail(dispatch_actors, order)["status"] == "DISPATCHING"


@pytest.mark.parametrize("reason", ["ROUTE_UNREACHABLE", "ETA_UNAVAILABLE", "NODE_NOT_MATCHED"])
def test_no_forced_matching(dispatch_actors, clock, monkeypatch, reason):
    order = d03.create(dispatch_actors).json()["data"]
    with SessionLocal.begin() as db:
        loc = db.get(DriverLocation, dispatch_actors["ids"][2])
        if reason == "ROUTE_UNREACHABLE":
            loc.longitude, loc.latitude = "117.108", "39.106"
        elif reason == "NODE_NOT_MATCHED":
            loc.longitude = "117.2"
        else:
            loc.longitude = "117.104"
            monkeypatch.setattr(
                EtaService,
                "from_history",
                staticmethod(lambda version, *a, **kw: EtaService(version, None)),
            )
    plan = propose(clock)
    assert not plan.suggestions
    assert plan.result.unmatched[0].reason == reason
    assert not commit(plan, clock)
    assert d06.detail(dispatch_actors, order)["status"] == "DISPATCHING"


def test_clipped_load_and_conflicting_future_window(dispatch_actors, clock):
    now = clock[0]
    driver_id = dispatch_actors["ids"][2]
    order = d03.create(dispatch_actors).json()["data"]
    with SessionLocal.begin() as db:
        row = db.get(RideOrder, int(order["id"]))
        values = {
            col.name: getattr(row, col.name)
            for col in RideOrder.__table__.columns
            if col.computed is None and col.name != "id"
        }
        values.update(driver_id=driver_id, status="COMPLETED")
        for i, (left, right) in enumerate([(135, 90), (100, 70), (60, 30)]):
            db.add(
                RideOrder(
                    **(
                        values
                        | {
                            "order_no": f"load{i}",
                            "accepted_at": now - timedelta(minutes=left),
                            "ended_at": now - timedelta(minutes=right),
                        }
                    )
                )
            )
    plan = propose(clock)
    assert plan.suggestions[0].driver.load_s == 80 * 60
    with SessionLocal.begin() as db:
        values.update(
            order_no="reservation",
            order_type="RESERVATION",
            status="ACCEPTED",
            appointment_at=now + timedelta(minutes=10),
            estimated_end_at=now + timedelta(minutes=50),
        )
        db.add(RideOrder(**values))
    assert propose(clock).result.unmatched[0].reason == "RESERVATION_CONFLICT"
    assert not commit(plan, clock)


def test_failure_rolls_back_offer_slots_logs_and_outbox(dispatch_actors, clock):
    order = d03.create(dispatch_actors).json()["data"]
    plan = propose(clock)
    counts = d03.counts()
    with SessionLocal() as db:

        @event.listens_for(db.connection(), "before_cursor_execute")
        def broken(conn, cursor, statement, parameters, context, many):
            if statement.startswith("INSERT INTO outbox_event"):
                raise RuntimeError("simulated failure")

        with pytest.raises(RuntimeError, match="simulated failure"):
            DispatchService.commit(db, plan, lambda: clock[0])
    assert d03.counts() == counts
    assert d06.detail(dispatch_actors, order)["status"] == "DISPATCHING"
    with SessionLocal() as db:
        assert db.scalar(select(DispatchOffer)) is None
        assert db.get(DriverProfile, dispatch_actors["ids"][2]).pending_offer_id is None


def test_benchmark_restores_identical_inputs():
    result = measure(6, 2)
    assert result["offers_per_round"] + result["waiting_per_round"] == 6
    assert len(result["totals_ms"]) == 2
    assert result["milliseconds"].keys() == {
        "snapshot",
        "routing",
        "prediction",
        "matrix",
        "solve",
        "commit",
        "total",
    }


def test_partial_batch_rechecks_each_pair_and_preserves_offer_identity():
    engine = create_engine("sqlite://")
    try:
        metadata().create_all(engine)
        with Session(engine) as db:
            _fixture(db, 8, 42)
            db.commit()
            plan = DispatchService.propose(db, NOW)
            db.commit()
            stale, *valid = plan.suggestions
            assert len(valid) > 1
            db.get(DriverProfile, stale.driver.driver_id).online = False
            db.commit()
            results = DispatchService.commit(db, plan, lambda: NOW)
            assert len(results) == plan.committed == len(valid)
            assert plan.retry_reason == "SNAPSHOT_CHANGED"
            assert db.get(RideOrder, stale.order.order_id).status == "DISPATCHING"
            assert db.get(DriverProfile, stale.driver.driver_id).pending_offer_id is None
            for item in valid:
                order = db.get(RideOrder, item.order.order_id)
                driver = db.get(DriverProfile, item.driver.driver_id)
                offer = db.get(DispatchOffer, driver.pending_offer_id)
                assert order.status == "OFFERED" and order.version == item.order.version + 1
                assert (offer.order_id, offer.driver_id) == (order.id, driver.id)
                assert offer.cost_json["cost"] == item.pair.cost
    finally:
        engine.dispose()
