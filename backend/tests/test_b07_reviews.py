"""B07 against real D03–D05 orders, sessions and driver profiles."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import test_d05_payment as d05
from sqlalchemy import delete, func, select

from app.db.session import SessionLocal
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.auth.service import digest, utcnow
from app.modules.driver.models import DriverProfile
from app.modules.order import service
from app.modules.order.models import OutboxEvent, RequestDedup
from app.modules.passenger import reviews
from app.modules.passenger.models import Review

actors = d05.actors
clock = d05.clock
channel = d05.channel
frozen = d05.frozen
client = d05.client
API = d05.API
LIST = API + "/drivers/me/reviews"


@pytest.fixture(autouse=True)
def synchronize_clock(monkeypatch, clock):
    # The real accept must not outrun the D04 fixture's frozen arrival time.
    monkeypatch.setattr(service, "utcnow", lambda: clock[0])
    monkeypatch.setattr(reviews, "utcnow", lambda: clock[0])


@pytest.fixture
def paid(actors, frozen):
    with SessionLocal() as db:
        original = db.get(DriverProfile, actors["ids"][2]).rating
    assert d05.pay(actors, frozen).status_code == 201
    yield frozen["id"]
    with SessionLocal.begin() as db:
        db.execute(delete(Review).where(Review.passenger_id == actors["ids"][0]))
        db.execute(delete(RequestDedup).where(RequestDedup.action == "review.submit"))
        db.get(DriverProfile, actors["ids"][2]).rating = original


def submit(users, order_id, key="review-1", role="PASSENGER", **fields):
    headers = users[role].copy()
    if key is not None:
        headers["Idempotency-Key"] = key
    return client.post(API + f"/orders/{order_id}/reviews", headers=headers, json=fields)


def test_unfinished_and_invalid_requests(actors, frozen):
    target = frozen["id"]
    response = submit(actors, target, score=5)
    assert response.status_code == 409 and response.json()["error"]["code"] == "STATE_CONFLICT"
    for invalid in [0, 6, "5", 2.5, True, None]:
        assert submit(actors, target, score=invalid).status_code == 422
    assert submit(actors, target, key=None, score=4).status_code == 422
    assert submit(actors, target, score=4, content="好" * 1001).status_code == 422
    assert submit(actors, target, score=4, driver_id="1").status_code == 422
    assert client.get(LIST).status_code == 401
    for params in ({"page": 0}, {"page_size": 101}, {"driver_id": "1"}):
        assert client.get(LIST, headers=actors["DRIVER"], params=params).status_code == 422
    with SessionLocal() as db:
        assert not db.scalar(select(Review))
        assert not db.scalar(select(RequestDedup).filter_by(action="review.submit"))


def test_ownership_once_replay_and_private_fields(actors, paid):
    for role in ("ADMIN", "DRIVER"):
        assert submit(actors, paid, role=role, score=5).status_code == 403
    for role in ("ADMIN", "PASSENGER"):
        assert client.get(LIST, headers=actors[role]).status_code == 403
    assert submit(actors, paid, role="OTHER", score=5).status_code == 404
    detail = API + "/orders/" + paid
    before = client.get(detail, headers=actors["PASSENGER"]).json()["data"]
    assert before["review_status"] == "AVAILABLE"
    assert before["driver"]["average_score"] is None
    first = submit(actors, paid, score=5, content="  司机很准时  ")
    assert first.status_code == 201, first.text
    replay = submit(actors, paid, score=5, content="司机很准时")
    assert replay.status_code == 201
    assert first.json()["data"] == replay.json()["data"]
    assert first.json()["trace_id"] != replay.json()["trace_id"]
    for target in (paid, "9999999"):
        changed = submit(actors, target, score=2)
        assert changed.status_code == 409 and changed.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"
    duplicate = submit(actors, paid, key="new", score=1)
    assert duplicate.status_code == 409 and duplicate.json()["error"]["code"] == "REVIEW_ALREADY_EXISTS"
    after = client.get(detail, headers=actors["PASSENGER"]).json()["data"]
    assert after["status"] == "COMPLETED" and after["version"] == before["version"]
    assert after["review_status"] == "SUBMITTED"
    assert after["driver"]["average_score"] == "5.00"
    profile = client.get(API + "/drivers/me", headers=actors["DRIVER"]).json()["data"]
    assert profile["average_score"] == "5.00" and profile["simulation_average_score"] is None
    assert "司机很准时" not in str(after)
    page = client.get(LIST, headers=actors["DRIVER"]).json()["data"]
    assert page["total"] == 1 and page["average_score"] == "5.00" and page["rating_version"] == "mean-v1"
    assert page["rating_updated_at"]
    assert page["items"] == [
        dict(first.json()["data"], score=5, content="司机很准时", created_at=page["rating_updated_at"])
    ]
    with SessionLocal() as db:
        assert db.get(DriverProfile, actors["ids"][2]).rating == Decimal("5.00")
        event = db.scalars(select(OutboxEvent).filter_by(event_key=f"order:{paid}:review")).one()
        dedup = db.scalars(select(RequestDedup).filter_by(action="review.submit")).one()
        assert "司机很准时" not in str([event.payload_json, dedup.result_json])


def test_other_driver_has_no_access(actors, paid):
    assert submit(actors, paid, score=3, content="独立司机评价").status_code == 201
    token = uuid4().hex
    with SessionLocal.begin() as db:
        other = UserAccount(
            phone="19807000001",
            password_hash="test-only",
            role="DRIVER",
            display_name="B07",
            identity_status="APPROVED",
        )
        db.add(other)
        db.flush()
        uid = other.id
        db.add(DriverProfile(account_id=uid))
        db.add(
            AuthSession(
                account_id=uid,
                session_version=other.session_version,
                token_digest=digest(token),
                expires_at=utcnow() + timedelta(hours=1),
            )
        )
    try:
        headers = {"Authorization": "Bearer " + token}
        page = client.get(LIST, headers=headers).json()["data"]
        assert page["items"] == [] and page["total"] == 0
        assert page["average_score"] is None and page["rating_updated_at"] is None
        assert (
            client.get(LIST, headers=headers, params={"driver_id": actors["ids"][2]}).status_code == 422
        )
        assert client.get(API + "/orders/" + paid, headers=headers).status_code == 404
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(AuthSession).filter_by(account_id=uid))
            db.execute(delete(DriverProfile).filter_by(account_id=uid))
            db.execute(delete(UserAccount).filter_by(id=uid))


def test_paging_uses_all_scores(actors, paid, clock):
    assert submit(actors, paid, score=5, content="   ").status_code == 201
    second = d05.d04.started(actors)
    assert second["status"] == "IN_TRIP" and second["driver"]["average_score"] == "5.00"
    d05.d04.sample(actors, second, clock, 0, distance="0")
    clock[0] += timedelta(seconds=15)
    d05.d04.sample(actors, second, clock, 1, distance="100")
    end = d05.d04.step(actors, second, "end").json()["data"]
    assert d05.pay(actors, end).status_code == 201
    assert submit(actors, end["id"], key="review-2", score=2).status_code == 201
    for n, score in enumerate([2, 5], 1):
        page = client.get(LIST, headers=actors["DRIVER"], params={"page": n, "page_size": 1}).json()[
            "data"
        ]
        assert page["average_score"] == "3.50" and page["total"] == 2
        assert len(page["items"]) == 1 and page["items"][0]["score"] == score
        assert page["items"][0]["content"] is None
    with SessionLocal() as db:
        assert db.get(DriverProfile, actors["ids"][2]).rating == Decimal("3.50")
    assert reviews._mean(33, 8) == Decimal("4.13")


@pytest.mark.parametrize("keys", [("same", "same"), ("first", "second")])
def test_concurrent_submit(actors, paid, keys):
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda k: submit(actors, paid, key=k, score=5), keys))
    if keys[0] == keys[1]:
        assert all(r.status_code == 201 for r in responses)
        assert responses[0].json()["data"] == responses[1].json()["data"]
    else:
        assert sorted(r.status_code for r in responses) == [201, 409]
    with SessionLocal() as db:
        assert db.scalar(select(func.count(Review.id))) == 1


def test_rating_failure_rolls_back_and_key_is_retryable(actors, paid, monkeypatch):
    def fail(*args):
        raise RuntimeError("rating unavailable")

    with monkeypatch.context() as patch:
        patch.setattr(reviews, "_mean", fail)
        with pytest.raises(RuntimeError, match="rating unavailable"):
            submit(actors, paid, score=1)
    with SessionLocal() as db:
        assert not db.scalar(select(Review))
        assert not db.scalar(select(RequestDedup).filter_by(action="review.submit"))
        assert not db.scalar(select(OutboxEvent).filter_by(event_key=f"order:{paid}:review"))
    assert submit(actors, paid, score=1).status_code == 201
