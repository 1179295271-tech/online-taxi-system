"""A06 acceptance through the HTTP, WebSocket and multi-process entry points."""

import json
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from urllib.request import Request, urlopen

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from starlette.websockets import WebSocketDisconnect
from test_d03_orders import command, create
from websockets.sync.client import connect

from app.core.config import settings
from app.db.session import SessionLocal
from app.main import app
from app.modules.auth import event_routes
from app.modules.order.models import OutboxEvent

pytest_plugins = ("test_d03_orders",)

WS = "/api/v1/ws"
INTERNAL = "/internal/events"
local = TestClient(app, client=("127.0.0.1", 31000))
SERVICE = "a06-test-only-service"
AUTH = {"Authorization": "Bearer " + SERVICE}


def login_frame(actor):
    return {"type": "authenticate", "access_token": actor["Authorization"].split()[1]}


def notice(order_id):
    with SessionLocal() as db:
        row = db.scalars(
            select(OutboxEvent).filter_by(aggregate_id=int(order_id)).order_by(OutboxEvent.id.desc())
        ).first()
        return {"event_id": str(row.id), "event_key": row.event_key, "order_id": order_id}


def test_deadline():
    started = time.monotonic()
    with local.websocket_connect(WS) as ws, pytest.raises(WebSocketDisconnect) as exc:
        ws.receive_json()
    assert exc.value.code == 4401 and exc.value.reason == "AUTH_TIMEOUT"
    assert 4.8 <= time.monotonic() - started < 8


@pytest.mark.parametrize(
    "path,headers", [(WS + "?token=unused", {}), (WS, {"origin": "https://other.invalid"})]
)
def test_handshake_restrictions(path, headers):
    with pytest.raises(WebSocketDisconnect), local.websocket_connect(path, headers=headers):
        pytest.fail("handshake must be rejected")


@pytest.mark.parametrize(
    "frame,code",
    [
        ({"type": "subscribe_order", "order_id": "1"}, 1008),
        ({"type": "authenticate", "access_token": "expired-test-token"}, 4401),
    ],
)
def test_first_frame(frame, code):
    with local.websocket_connect(WS) as ws, pytest.raises(WebSocketDisconnect) as exc:
        ws.send_json(frame)
        ws.receive_json()
    assert exc.value.code == code


def test_ownership_session_and_reassignment(actors, monkeypatch):
    monkeypatch.setattr(event_routes, "POLL_SECONDS", 0.05)
    order = create(actors).json()["data"]
    sub = {"type": "subscribe_order", "order_id": order["id"]}
    for role in ("OTHER", "DRIVER", "ADMIN"):
        with local.websocket_connect(WS) as ws, pytest.raises(WebSocketDisconnect) as exc:
            ws.send_json(login_frame(actors[role]))
            if role != "ADMIN":
                assert ws.receive_json()["type"] == "authenticated"
                ws.send_json(sub)
            ws.receive_json()
        assert exc.value.code == 4403
    assert command(actors, order, "accept").status_code == 200
    with local.websocket_connect(WS) as ws, pytest.raises(WebSocketDisconnect) as exc:
        ws.send_json(login_frame(actors["DRIVER"]))
        assert ws.receive_json()["type"] == "authenticated"
        ws.send_json(sub)
        assert ws.receive_json()["type"] == "subscribed"
        assert ws.receive_json()["version"] == 2
        # D may reassign a driver while the old connection is still open.
        from app.modules.order.models import RideOrder

        with SessionLocal.begin() as db:
            db.get(RideOrder, int(order["id"])).driver_id = None
        ws.receive_json()
    assert exc.value.code == 4403
    with local.websocket_connect(WS) as ws, pytest.raises(WebSocketDisconnect) as exc:
        ws.send_json(login_frame(actors["PASSENGER"]))
        assert ws.receive_json()["type"] == "authenticated"
        assert local.post("/api/v1/auth/logout", headers=actors["PASSENGER"]).status_code == 200
        ws.receive_json()
    assert exc.value.code == 4401


def test_rolled_back_event_cannot_be_published(actors, monkeypatch):
    order_id = create(actors).json()["data"]["id"]
    monkeypatch.setattr(settings, "internal_events_token", SecretStr(SERVICE))
    with SessionLocal() as db:
        row = OutboxEvent(
            aggregate_id=int(order_id),
            event_key="a06-rollback",
            event_type="payment_changed",
            payload_json={"version": 1},
        )
        db.add(row)
        db.flush()
        body = {"event_id": str(row.id), "event_key": row.event_key, "order_id": order_id}
        assert local.post(INTERNAL, headers=AUTH, json=body).status_code == 404
        db.rollback()
    assert local.post(INTERNAL, headers=AUTH, json=body).status_code == 404


def test_publisher_checks_and_replay(actors, monkeypatch):
    order_id = create(actors).json()["data"]["id"]
    body = notice(order_id)
    monkeypatch.setattr(settings, "internal_events_token", None)
    assert local.post(INTERNAL, headers=AUTH, json=body).status_code == 503
    monkeypatch.setattr(settings, "internal_events_token", SecretStr(SERVICE))
    assert local.post(INTERNAL, headers=actors["PASSENGER"], json=body).status_code == 401
    assert local.post(INTERNAL, json=body).status_code == 401
    remote = TestClient(app, client=("192.0.2.1", 1000))
    assert remote.post(INTERNAL, headers=AUTH, json=body).status_code == 403
    assert (
        local.post(INTERNAL, headers=AUTH | {"Forwarded": "for=127.0.0.1"}, json=body).status_code == 403
    )
    for wrong in ({"order_id": "999"}, {"event_id": "999999999"}, {"event_key": "wrong"}):
        assert local.post(INTERNAL, headers=AUTH, json=body | wrong).status_code == 404
    assert local.post(INTERNAL, headers=AUTH, json=body | {"payload": {}}).status_code == 422
    with ThreadPoolExecutor(max_workers=6) as workers:
        replies = list(workers.map(lambda _: local.post(INTERNAL, headers=AUTH, json=body), range(6)))
    assert all(reply.status_code == 200 for reply in replies)
    assert len({reply.json()["data"]["delivery_id"] for reply in replies}) == 1
    first = replies[0]
    assert local.post(INTERNAL, headers=AUTH, json=body).json()["data"] == first.json()["data"]


def test_only_public_hint_fields_leave_transport(actors, monkeypatch):
    order_id = create(actors).json()["data"]["id"]
    monkeypatch.setattr(settings, "internal_events_token", SecretStr(SERVICE))
    monkeypatch.setattr(event_routes, "POLL_SECONDS", 0.05)
    with local.websocket_connect(WS) as ws:
        ws.send_json(login_frame(actors["PASSENGER"]))
        assert ws.receive_json()["type"] == "authenticated"
        ws.send_json({"type": "subscribe_order", "order_id": order_id})
        assert ws.receive_json()["type"] == "subscribed"
        assert ws.receive_json()["type"] == "resync_required"
        for kind, version, expected in (
            ("payment_changed", 1, "payment_changed"),
            ("driver_position", 1, "driver_position"),
            ("future_event", 1, "resync_required"),
            ("order_changed", None, "resync_required"),
        ):
            with SessionLocal.begin() as db:
                row = OutboxEvent(
                    aggregate_id=int(order_id),
                    event_key="test:" + kind,
                    event_type=kind,
                    payload_json={"version": version, "private": "internal-only"},
                )
                db.add(row)
                db.flush()
                body = {"event_id": str(row.id), "event_key": row.event_key, "order_id": order_id}
            assert local.post(INTERNAL, headers=AUTH, json=body).status_code == 200
            assert ws.receive_json() == {**body, "type": expected, "version": 1}


@contextmanager
def api_process(log_path):
    # Uvicorn chooses an available port itself, including on Windows CI.
    with log_path.open("wb") as log:
        proc = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main:app",
                "--host",
                "127.0.0.1",
                "--port",
                "0",
                "--no-access-log",
            ],
            env={**os.environ, "INTERNAL_EVENTS_TOKEN": SERVICE},
            stdout=log,
            stderr=log,
        )
        try:
            deadline = time.monotonic() + 30
            while time.monotonic() < deadline and proc.poll() is None:
                match = re.search(
                    rb"Uvicorn running on http://127\.0\.0\.1:(\d+)", log_path.read_bytes()
                )
                if match:
                    yield "127.0.0.1:" + match.group(1).decode()
                    return
                time.sleep(0.1)
            pytest.fail("A06 test API failed to start")
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=8)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def test_two_process_delivery_and_reconnection(actors, tmp_path):
    order = create(actors).json()["data"]
    first = notice(order["id"])
    sub = {"type": "subscribe_order", "order_id": order["id"]}
    with (
        api_process(tmp_path / "subscriber.log") as subscriber,
        api_process(tmp_path / "publisher.log") as publisher,
    ):

        def send_event(body):
            request = Request(
                "http://" + publisher + INTERNAL,
                data=json.dumps(body).encode(),
                headers=AUTH | {"Content-Type": "application/json"},
            )
            with urlopen(request, timeout=8) as response:
                return json.load(response)["data"]

        def subscribe(ws):
            ws.send(json.dumps(login_frame(actors["PASSENGER"])))
            assert json.loads(ws.recv(timeout=5))["type"] == "authenticated"
            ws.send(json.dumps(sub))
            assert json.loads(ws.recv(timeout=5)) == {"type": "subscribed", "order_id": order["id"]}
            return json.loads(ws.recv(timeout=5))

        url = "ws://" + subscriber + WS
        with connect(url, proxy=None, open_timeout=5) as ws:
            assert subscribe(ws)["version"] == 1
            accepted = command(actors, order, "accept").json()["data"]
            second = notice(order["id"])
            receipt = send_event(second)
            assert send_event(second) == receipt
            send_event(first)
            for expected, version in ((second, 2), (first, 1)):
                assert json.loads(ws.recv(timeout=6)) == {
                    "type": "order_changed",
                    **expected,
                    "version": version,
                }
            with pytest.raises(TimeoutError):
                ws.recv(timeout=1.2)
        cancelled = command(actors, accepted, "cancel", reason="取消测试").json()["data"]
        send_event(notice(order["id"]))
        with connect(url, proxy=None, open_timeout=5) as ws:
            assert subscribe(ws) == {
                "type": "resync_required",
                "order_id": order["id"],
                "version": cancelled["version"],
            }
            snapshot = local.get("/api/v1/orders/" + order["id"], headers=actors["PASSENGER"]).json()[
                "data"
            ]
            assert snapshot["version"] == cancelled["version"] and snapshot["status"] == "CANCELLED"
