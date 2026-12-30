"""D10: transactional visibility, receipt recovery and the running worker/A06 boundary."""

import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Event

from sqlalchemy import func, select
from test_a06_events import SERVICE, WS, api_process, login_frame
from test_c05_locations import sample, upload
from test_d03_orders import API, client, command, create
from websockets.sync.client import connect

from app.db.session import SessionLocal
from app.modules.auth.event_transport import DeliveryReceipt, publish
from app.modules.auth.models import EventDelivery
from app.modules.order.models import OutboxEvent
from app.workers import outbox

pytest_plugins = ("test_d03_orders",)


def receive(notice):
    with SessionLocal() as db:
        return publish(db, notice)


def test_scan_only_committed_rows(actors):
    order = create(actors).json()["data"]
    assert outbox.publish_pending(10, receive) == (1, 0)
    with SessionLocal() as writer:
        writer.add(
            OutboxEvent(
                event_key="rolled-back",
                aggregate_id=int(order["id"]),
                event_type="order_changed",
                payload_json={"version": 2},
            )
        )
        writer.flush()
        assert outbox.publish_pending(10, receive) == (0, 0)
        writer.rollback()
    assert outbox.publish_pending(10, receive) == (0, 0)
    with SessionLocal() as db:
        assert db.scalar(select(func.count(EventDelivery.id))) == 1


def test_lost_receipt_retry_and_ready_events_progress(actors, monkeypatch):
    order = create(actors).json()["data"]
    instant = outbox.utcnow()
    monkeypatch.setattr(outbox, "utcnow", lambda: instant)
    receipts = []

    def lose_response(notice):
        receipts.append(receive(notice))
        raise outbox.DeliveryError("connection closed")

    assert outbox.publish_pending(1, lose_response) == (0, 1)
    assert command(actors, order, "accept").status_code == 200
    assert outbox.publish_pending(1, receive) == (1, 0)
    assert outbox.publish_pending(10, receive) == (0, 0)
    instant += timedelta(seconds=2)
    wrong = DeliveryReceipt(event_id="999999", delivery_id="1")
    assert outbox.publish_pending(10, lambda _: wrong) == (0, 1)
    instant += timedelta(seconds=4)

    def replay(notice):
        receipts.append(receive(notice))
        return receipts[-1]

    assert outbox.publish_pending(10, replay) == (1, 0)
    assert receipts[0] == receipts[1]
    with SessionLocal() as db:
        first = db.get(OutboxEvent, int(receipts[0].event_id))
        assert first.attempts == 3 and first.published_at and first.next_attempt_at is None
        assert db.scalar(select(func.count(EventDelivery.id))) == 2


def test_late_failure_cannot_reopen_an_acknowledged_event(actors):
    create(actors).raise_for_status()
    received, release = Event(), Event()

    def delayed_failure(notice):
        receive(notice)
        received.set()
        assert release.wait(8)
        raise outbox.DeliveryError("late timeout")

    with ThreadPoolExecutor(max_workers=1) as pool:
        late = pool.submit(outbox.publish_pending, 1, delayed_failure)
        try:
            assert received.wait(8)
            assert outbox.publish_pending(1, receive) == (1, 0)
        finally:
            release.set()
        assert late.result() == (0, 0)
    with SessionLocal() as db:
        row = db.scalars(select(OutboxEvent)).one()
        assert row.published_at and row.next_attempt_at is None
        assert db.scalar(select(func.count(EventDelivery.id))) == 1


def test_worker_cli_to_subscriber_and_order_snapshot(actors, tmp_path):
    order = create(actors).json()["data"]
    path = API + "/orders/" + order["id"]
    with api_process(tmp_path / "api.log") as address, connect("ws://" + address + WS, proxy=None) as ws:
        ws.send(json.dumps(login_frame(actors["PASSENGER"])))
        assert json.loads(ws.recv(timeout=5))["type"] == "authenticated"
        ws.send(json.dumps({"type": "subscribe_order", "order_id": order["id"]}))
        assert json.loads(ws.recv(timeout=5))["type"] == "subscribed"
        assert json.loads(ws.recv(timeout=5))["type"] == "resync_required"
        accepted = command(actors, order, "accept").json()["data"]
        sampled = datetime.now(UTC)
        for offset in (0, 0, 1):
            assert upload(actors, sample(sampled + timedelta(seconds=offset))).status_code == 200
        result = subprocess.run(
            [sys.executable, "-m", "app.workers", "--publish-events"],
            env={
                **os.environ,
                "INTERNAL_EVENTS_PORT": address.split(":")[1],
                "INTERNAL_EVENTS_TOKEN": SERVICE,
            },
            capture_output=True,
            check=False,
            timeout=30,
        )
        assert result.returncode == 0, result.stderr
        hints = [json.loads(ws.recv(timeout=5)) for _ in range(4)]
        assert [hint["type"] for hint in hints] == [
            "order_changed",
            "order_changed",
            "driver_position",
            "driver_position",
        ]
        assert {h["version"] for h in hints[1:]} == {accepted["version"]}
        assert len({h["event_key"] for h in hints}) == 4
        assert all(set(h) == {"type", "order_id", "event_id", "event_key", "version"} for h in hints)
        position = client.get(path, headers=actors["PASSENGER"]).json()["data"]["position"]
        assert position["longitude"] == 117.1 and position["source"] == "SIMULATED"
        assert client.get(path, headers=actors["OTHER"]).status_code == 404
        with SessionLocal() as db:
            assert (
                db.scalar(select(func.count(OutboxEvent.id)).where(OutboxEvent.published_at.is_(None)))
                == 0
            )
    # No live socket: authoritative GET observes cancellation and stops exposing live location.
    cancelled = command(actors, accepted, "cancel", reason="D10验证").json()["data"]
    snapshot = client.get(path, headers=actors["PASSENGER"]).json()["data"]
    assert snapshot["status"] == "CANCELLED" and snapshot["version"] == cancelled["version"]
    assert snapshot["position"] is None
