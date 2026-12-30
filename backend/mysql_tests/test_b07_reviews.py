"""B07 simultaneous reviews on the disposable MySQL 8.4 database."""

from decimal import Decimal

import sqlalchemy as sa
import test_d03_concurrency as d03
import test_d05_settlement as d05

from app.core.http import BusinessError
from app.integrations.payment.adapter import TestPaymentAdapter as Adapter
from app.modules.driver.models import DriverProfile
from app.modules.order.models import RequestDedup
from app.modules.passenger.models import Review
from app.modules.passenger.reviews import ReviewService
from app.modules.passenger.schemas import ReviewInput


def test_two_passengers_one_driver_with_concurrent_replays(environment, tmp_path, monkeypatch):
    factory, ids = environment
    port = Adapter(tmp_path / "b07.db")
    orders = {}
    for passenger in (0, 1):
        order = d05.frozen(environment, monkeypatch, passenger)
        assert d05.pay(environment, order, passenger, port)().status == "SUCCEEDED"
        orders[passenger] = order.id
    with factory() as db:
        profile = db.scalar(sa.select(DriverProfile).filter_by(account_id=ids["DRIVER"][0][0]))
        before = profile.rating, profile.version

    def submit(passenger, key="b07-same"):
        def invoke():
            with factory() as db:
                return ReviewService.submit(
                    db,
                    d03.principal(db, ids["PASSENGER"][passenger]),
                    orders[passenger],
                    ReviewInput(score=(5, 2)[passenger]),
                    key,
                )

        return invoke

    try:
        results = d03.run_race([submit(0), submit(1)] * 5)
        assert all(not isinstance(r, BusinessError) for r in results)
        assert len({r.review_id for r in results}) == 2
        duplicates = d03.run_race([submit(0, f"b07-another-{i}") for i in range(5)])
        assert all(
            isinstance(r, BusinessError) and r.code == "REVIEW_ALREADY_EXISTS" for r in duplicates
        )
        with factory() as db:
            refreshed = db.get(DriverProfile, profile.id)
            assert refreshed.rating == Decimal("3.50") and refreshed.version == before[1] + 2
            assert db.scalar(sa.select(sa.func.count(Review.id)).filter_by(driver_id=profile.id)) == 2
    finally:
        with factory.begin() as db:
            db.execute(sa.delete(Review).where(Review.driver_id == profile.id))
            db.execute(sa.delete(RequestDedup).where(RequestDedup.action == "review.submit"))
            driver = db.get(DriverProfile, profile.id)
            driver.rating, driver.version = before
