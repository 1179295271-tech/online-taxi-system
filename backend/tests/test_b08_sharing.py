"""B08 shares, ticket privacy, static routing and bounded exports via HTTP."""

import csv
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from io import BytesIO, StringIO
from time import perf_counter

import pytest
import test_c07_tickets as c07
import test_d03_orders as d03
from pypdf import PdfReader
from sqlalchemy import delete, insert, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.auth.service import digest
from app.modules.order.models import RequestDedup, RideOrder
from app.modules.passenger import shares
from app.modules.passenger.exports import csv_cell
from app.modules.passenger.models import TripShare

actors = d03.actors
client = d03.client
API = d03.API
cleanup = c07.cleanup
EXPORT = API + "/orders/export"


@pytest.fixture
def ride(actors, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "private_file_root", tmp_path)
    monkeypatch.setattr(settings, "trip_share_key", None)
    order = d03.create(actors).json()["data"]
    yield order
    with SessionLocal.begin() as db:
        db.execute(delete(TripShare))
        db.execute(delete(RequestDedup).filter_by(action="trip.share"))


def manage(ride):
    return API + "/orders/" + ride["id"] + "/shares"


def create(ride, headers, key="b08-test"):
    return client.post(manage(ride), headers=headers | {"Idempotency-Key": key})


def public(link):
    return client.get(API + "/shares/" + link["url"].split("#")[1])


def test_replay_lifetime_and_ticket_redaction(actors, ride, monkeypatch, cleanup):
    owner = actors["PASSENGER"]
    file_id = c07.upload(owner, cleanup)
    ticket = c07.create_ticket(
        owner,
        {
            "ticket_type": "COMPLAINT",
            "order_id": ride["id"],
            "content": "测试隐私内容",
            "evidence_file_ids": [file_id],
        },
    )
    assert ticket.status_code == 201
    assert client.get(API + "/tickets", headers=owner).json()["data"]["total"] == 1
    assert client.get(API + "/tickets", headers=actors["OTHER"]).json()["data"]["total"] == 0
    start = datetime(2026, 12, 30, 14, 0)
    monkeypatch.setattr(shares, "utcnow", lambda: start)
    created = create(ride, owner)
    assert created.status_code == 201, created.text
    link = created.json()["data"]
    assert link["url"].startswith("/share#")
    assert datetime.fromisoformat(link["expires_at"]) == start.replace(tzinfo=UTC) + timedelta(hours=24)
    assert create(ride, owner).json()["data"] == link
    token = link["url"].split("#")[1]
    with SessionLocal() as db:
        row = db.scalars(select(TripShare)).one()
        assert row.token_digest == digest(token)
        record = db.scalars(select(RequestDedup).filter_by(action="trip.share")).one()
        assert token not in str(record.result_json)
    page = public(link)
    assert page.status_code == 200 and page.headers["cache-control"] == "no-store"
    data = page.json()["data"]
    assert set(data) == {
        "order_type",
        "status",
        "created_at",
        "appointment_at",
        "started_at",
        "ended_at",
        "expires_at",
        "simulated",
    }
    assert data["status"] == ride["status"] and "测试隐私内容" not in page.text
    assert client.get(API + "/files/" + file_id).status_code == 401
    cancelled = d03.command(actors, ride, "cancel", reason="不公开的取消原因")
    assert cancelled.status_code == 200
    assert public(link).json()["data"]["status"] == "CANCELLED"
    assert "不公开" not in public(link).text
    monkeypatch.setattr(shares, "utcnow", lambda: start + timedelta(hours=24))
    assert public(link).status_code == 404 and create(ride, owner).status_code == 404
    assert client.get(manage(ride), headers=owner).json()["data"]["total"] == 0
    assert client.get(API + "/shares/invalid").status_code == 404


def test_manage_only_own_links_and_revoke_after_reload(actors, ride):
    owner = actors["PASSENGER"]
    path = manage(ride)
    assert client.post(path, headers=owner).status_code == 422
    assert client.post(path).status_code == 401
    first = create(ride, owner).json()["data"]
    second = create(ride, owner, "second").json()["data"]
    assert first["url"] != second["url"]
    info = client.get(path, headers=owner).json()["data"]
    assert info["total"] == 2 and "url" not in info["items"][0]
    for role, code in (("DRIVER", 403), ("ADMIN", 403), ("OTHER", 404)):
        h = actors[role]
        assert create(ride, h).status_code == code
        assert client.get(path, headers=h).status_code == code
        assert client.delete(path + "/" + first["share_id"], headers=h).status_code == code
    assert public(first).status_code == 200
    assert d03.command(actors, ride, "cancel", reason="测试").status_code == 200
    another = d03.create(actors).json()["data"]
    assert create(another, owner).status_code == 409
    assert client.delete(manage(another) + "/" + first["share_id"], headers=owner).status_code == 404
    for _ in range(2):
        assert client.delete(path + "/" + first["share_id"], headers=owner).status_code == 200
    assert public(first).status_code == 404 and public(second).status_code == 200
    assert create(ride, owner).status_code == 404
    assert client.get(path, headers=owner).json()["data"]["total"] == 1


def test_share_race_and_failed_key_rollback(actors, ride, monkeypatch):
    h = actors["PASSENGER"]
    with monkeypatch.context() as m:
        m.setattr(settings, "app_env", "production")
        assert create(ride, h).status_code == 503
    with ThreadPoolExecutor(max_workers=3) as pool:
        replies = list(pool.map(lambda _: create(ride, h), range(3)))
    assert all(r.status_code == 201 for r in replies)
    assert len({r.json()["data"]["url"] for r in replies}) == 1
    assert client.get(manage(ride), headers=h).json()["data"]["total"] == 1


def download(headers, fmt="csv", **filters):
    return client.get(EXPORT, headers=headers, params={"format": fmt, **filters})


def read_csv(r):
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    return list(csv.reader(StringIO(r.content.decode("utf-8-sig"))))


def test_export_scope_filters_and_static_path(actors, ride):
    h = actors["PASSENGER"]
    assert download({}).status_code == 401
    for role in ("ADMIN", "DRIVER"):
        assert download(actors[role], "pdf").status_code == 403
    for query in (
        {"passenger_id": "1"},
        {"order_id": ride["id"]},
        {"page": 2},
        {"from": "2026-01-01"},
        {"from": "2026-10-01T00:00:00Z", "to": "2026-10-01T00:00:00Z"},
    ):
        r = download(h, **query)
        assert r.status_code == 422, r.text
    assert download(h, "xlsx").status_code == 422
    assert len(read_csv(download(actors["OTHER"]))) == 1
    assert len(read_csv(download(h, order_type="RESERVATION"))) == 1
    assert len(read_csv(download(h, status="COMPLETED"))) == 1
    assert len(read_csv(download(h, to=ride["created_at"]))) == 1
    result = download(
        h, status=ride["status"], order_type=ride["order_type"], **{"from": ride["created_at"]}
    )
    assert 'filename="my-trips.csv"' in result.headers["content-disposition"]
    rows = read_csv(result)
    assert len(rows) == 2 and rows[1][0] == ride["order_no"] and len(rows[1]) == 5
    assert rows[1][-1] == "" and "北门" not in result.text
    assert client.get(API + "/orders/" + ride["id"], headers=h).status_code == 200


@pytest.mark.parametrize("prefix", ["=", "+", "-", "@", " \t=", "\ufeff@", "\r", "\n", "＋"])
def test_csv_formula_prefix(prefix):
    assert csv_cell(prefix + "SUM(1,2)").startswith("'")


def test_export_bound_pdf_and_formula_cells(actors, ride):
    h = actors["PASSENGER"]
    with SessionLocal.begin() as db:
        row = db.get(RideOrder, int(ride["id"]))
        row.order_no = " =SUM(1,2)"
        clone = {
            c.name: getattr(row, c.name)
            for c in RideOrder.__table__.columns
            if not c.computed and c.name != "id"
        }
        clone.update(status="COMPLETED", actual_fare=2760)
        db.execute(insert(RideOrder), [dict(clone, order_no=f"R{i:030}") for i in range(999)])
    for fmt in ("csv", "pdf"):
        start = perf_counter()
        result = download(h, fmt)
        print(f"1000 orders ({fmt}): {perf_counter() - start:.3f}s")
        assert result.status_code == 200
        assert result.headers["cache-control"] == "no-store"
        if fmt == "csv":
            rows = read_csv(result)
            assert len(rows) == 1001 and rows[-1][0] == "' =SUM(1,2)"
            assert rows[1][-1] == "2760.00"
        else:
            assert result.headers["content-type"] == "application/pdf"
            pdf = PdfReader(BytesIO(result.content))
            assert len(pdf.pages) == 34
            text = pdf.pages[0].extract_text()
            assert "历史行程" in text and "2760.00" in text and "北门" not in text
            assert "SUM(1,2)" in pdf.pages[-1].extract_text()
    with SessionLocal.begin() as db:
        db.execute(insert(RideOrder), [dict(clone, order_no="over-limit")])
    for fmt in ("csv", "pdf"):
        denied = download(h, fmt)
        assert denied.status_code == 422 and denied.json()["error"]["code"] == "EXPORT_LIMIT_EXCEEDED"
