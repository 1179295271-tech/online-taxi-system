"""D90 bounded local process latency. These are smoke measurements, not load tests."""

import json
import os
import subprocess
import sys
import time
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from test_a06_events import SERVICE, WS, api_process, login_frame
from test_d03_orders import API, client, command, create
from test_d06_scheduling import reservation
from websockets.sync.client import connect

from app.db.session import SessionLocal
from app.modules.intelligent.experiment_evaluation import distribution
from app.modules.order.models import RideOrder

pytest_plugins = ("test_d03_orders",)


def evidence(name, value):
    # Opt-in JSON evidence for the acceptance report, outside the ordinary test run.
    # Do not persist session tokens, ports, paths, raw HTTP bodies or user data.
    if folder := os.getenv("D90_EVIDENCE_DIR"):
        from pathlib import Path

        target = Path(folder)
        target.mkdir(parents=True, exist_ok=True)
        (target / (name + ".json")).write_text(json.dumps(value, indent=2) + "\n", "utf8")


def test_live_worker_status_visibility(actors, tmp_path):
    elapsed = []
    with api_process(tmp_path / "api.log") as address, (tmp_path / "worker.log").open("w") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.workers", "--publish-events", "--watch"],
            env={
                **os.environ,
                "INTERNAL_EVENTS_PORT": address.split(":")[1],
                "INTERNAL_EVENTS_TOKEN": SERVICE,
            },
            stdout=log,
            stderr=log,
        )
        try:
            for _ in range(5):
                order = create(actors).json()["data"]
                with connect("ws://" + address + WS, proxy=None) as ws:
                    ws.send(json.dumps(login_frame(actors["PASSENGER"])))
                    assert json.loads(ws.recv(timeout=5))["type"] == "authenticated"
                    ws.send(json.dumps({"type": "subscribe_order", "order_id": order["id"]}))
                    assert json.loads(ws.recv(timeout=5))["type"] == "subscribed"
                    assert json.loads(ws.recv(timeout=5))["type"] == "resync_required"
                    for action in ("accept", "cancel"):
                        started = time.perf_counter()
                        response = command(
                            actors, order, action, **({"reason": "D90"} if action == "cancel" else {})
                        )
                        assert response.status_code == 200, response.text
                        order = response.json()["data"]
                        deadline = time.monotonic() + 8
                        while True:
                            hint = json.loads(ws.recv(timeout=max(0.01, deadline - time.monotonic())))
                            if hint.get("version") == order["version"]:
                                break
                            assert time.monotonic() < deadline
                        current = client.get(API + "/orders/" + order["id"], headers=actors["PASSENGER"])
                        assert current.json()["data"]["status"] == order["status"]
                        elapsed.append(time.perf_counter() - started)
            assert process.poll() is None
        finally:
            process.terminate()
            process.wait(timeout=15)
    stats = distribution(elapsed)
    evidence(
        "d90_status_visibility_seconds",
        {
            "samples": elapsed,
            "stats": stats,
            "scope": "10 local accept/cancel commands through HTTP, watch publisher, A06 WebSocket and authoritative GET; no concurrent load",
        },
    )
    assert stats["p95"] <= 5


def test_live_worker_reservation_trigger_delay(actors, tmp_path):
    elapsed = []
    with (tmp_path / "schedule.log").open("w") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "app.workers", "--scan-orders", "--watch"],
            env=os.environ.copy(),
            stdout=log,
            stderr=log,
        )
        try:
            for index in range(5):
                at = datetime.now(UTC) + timedelta(hours=2 + index)
                response = reservation(actors, at)
                assert response.status_code == 201, response.text
                order = response.json()["data"]
                due = datetime.now(UTC).replace(tzinfo=None) + timedelta(seconds=1)
                # Compress the pre-dispatch wait only. Real creation boundaries
                # and appointment/quote consistency have separate D06 coverage.
                with SessionLocal.begin() as db:
                    db.get(RideOrder, int(order["id"])).dispatch_at = due
                deadline = time.monotonic() + 12
                while True:
                    with SessionLocal() as db:
                        state = db.execute(
                            select(RideOrder.status, RideOrder.version).where(
                                RideOrder.id == int(order["id"])
                            )
                        ).one()
                    if state.status != "SCHEDULED":
                        delay = (datetime.now(UTC).replace(tzinfo=None) - due).total_seconds()
                        assert state.status in ("DISPATCHING", "OFFERED") and delay >= 0
                        elapsed.append(delay)
                        break
                    assert process.poll() is None and time.monotonic() < deadline
                    time.sleep(0.05)
                order["version"] = state.version
                assert command(actors, order, "cancel", reason="D90").status_code == 200
            assert process.poll() is None
        finally:
            process.terminate()
            process.wait(timeout=15)
    stats = distribution(elapsed)
    evidence(
        "d90_reservation_trigger_seconds",
        {
            "samples": elapsed,
            "stats": stats,
            "scope": "5 local due reservations through real --scan-orders --watch, 50ms observer polling; compressed due-time fixture, no concurrent load",
        },
    )
    assert stats["p95"] <= 10
