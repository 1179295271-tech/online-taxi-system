"""Personal coupons must work through the existing booking and cancellation flow."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
import test_d03_orders as d03
from sqlalchemy import delete, select, update
from test_d02_quote import request_body

from app.db.session import SessionLocal
from app.modules.admin.coupons import daily_key
from app.modules.admin.models import AuditEvent, CouponIssue, Promotion, PromotionVersion
from app.modules.intelligent.models import RouteQuote
from app.modules.order.models import PromotionHold, PromotionQuota, RideOrder

actors = d03.actors


@pytest.fixture
def wallet(actors):
    yield actors
    with SessionLocal.begin() as db:
        ids = list(db.scalars(select(CouponIssue.promotion_id)))
        versions = select(PromotionVersion.id).where(PromotionVersion.promotion_id.in_(ids))
        db.execute(delete(PromotionHold).where(PromotionHold.promotion_version_id.in_(versions)))
        for model in (RideOrder, RouteQuote):
            db.execute(
                update(model)
                .where(model.promotion_version_id.in_(versions))
                .values(promotion_version_id=None)
            )
        db.execute(delete(PromotionQuota).where(PromotionQuota.promotion_id.in_(ids)))
        db.execute(delete(AuditEvent).filter_by(action="ISSUE"))
        db.execute(delete(CouponIssue))
        db.execute(delete(PromotionVersion).where(PromotionVersion.promotion_id.in_(ids)))
        db.execute(delete(Promotion).where(Promotion.id.in_(ids)))


def test_daily_claim_replay_ownership_and_beijing_midnight(wallet):
    path = d03.API + "/me/coupons"

    def claim(_):
        response = d03.client.post(path + "/daily", headers=wallet["PASSENGER"])
        assert response.status_code == 200
        return response.json()["data"]["promotion_version_id"]

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert len(set(pool.map(claim, range(4)))) == 1
    state = d03.client.get(path, headers=wallet["PASSENGER"]).json()["data"]
    assert state["claimed_today"] and len(state["coupons"]) == 1 and len(state["offers"]) == 3
    assert not d03.client.get(path, headers=wallet["OTHER"]).json()["data"]["coupons"]
    assert d03.client.post(path + "/daily", headers=wallet["DRIVER"]).status_code == 403
    utc = datetime(2027, 1, 1, 15, 59, 59, tzinfo=UTC)
    assert daily_key(1, utc) != daily_key(1, utc + timedelta(seconds=1))


def test_admin_issue_quote_book_cancel(wallet):
    path = d03.API + "/admin/coupons"
    body = {"phone": "19900000001", "discount_amount": "4.00", "min_fare": "0.00"}
    headers = wallet["ADMIN"] | {"Idempotency-Key": str(uuid4())}

    def grant(body):
        return d03.client.post(path, headers=headers, json=body)

    assert (
        d03.client.post(
            path, headers=wallet["PASSENGER"] | {"Idempotency-Key": str(uuid4())}, json=body
        ).status_code
        == 403
    )
    assert grant(body | {"phone": "19900000002"}).status_code == 404
    receipt = grant(body).json()["data"]
    assert grant(body).json()["data"] == receipt and receipt["source"] == "ADMIN"
    assert grant(body | {"discount_amount": "5.00"}).status_code == 409
    vid = receipt["promotion_version_id"]
    q = request_body() | {"promotion_version_id": vid}
    params = {"vehicle_type_id": q["vehicle_type_id"], "fare": "8.00", "departure_at": q["departure_at"]}

    def listed(role):
        rows = d03.client.get(d03.API + "/promotions", headers=wallet[role], params=params).json()[
            "data"
        ]
        return vid in [r["promotion_version_id"] for r in rows]

    assert listed("PASSENGER") and not listed("OTHER")
    assert d03.client.post(d03.API + "/quotes", headers=wallet["OTHER"], json=q).status_code == 409
    offer = d03.client.post(d03.API + "/quotes", headers=wallet["PASSENGER"], json=q).json()["data"]
    assert offer["fare"]["discount"] == "4.00"
    order = d03.create(wallet, quote_id=offer["quote_id"], key="coupon-center-order").json()["data"]
    assert not listed("PASSENGER")
    assert (
        d03.command(wallet, order, "cancel", reason="取消", key="coupon-center-cancel").status_code
        == 200
    )
    assert listed("PASSENGER")
    with SessionLocal.begin() as db:
        db.get(PromotionVersion, int(vid)).valid_until = datetime.now(UTC).replace(
            tzinfo=None
        ) - timedelta(seconds=1)
    assert not d03.client.get(d03.API + "/me/coupons", headers=wallet["PASSENGER"]).json()["data"][
        "coupons"
    ]
