"""Exercise simultaneous D03-backed share requests under MySQL row locks."""

import sqlalchemy as sa
import test_d03_concurrency as d03

from app.core.config import settings
from app.modules.order.models import RequestDedup
from app.modules.passenger import shares
from app.modules.passenger.models import TripShare


def test_same_share_key_returns_one_link(environment, tmp_path, monkeypatch):
    factory, ids = environment
    monkeypatch.setattr(settings, "private_file_root", tmp_path)
    monkeypatch.setattr(settings, "trip_share_key", None)
    order = d03.created(environment)

    def submit():
        with factory() as db:
            passenger = d03.principal(db, ids["PASSENGER"][0])
            return shares.create(db, passenger, order.id, "b08-same-request")

    try:
        links = d03.run_race([submit] * 5)
        assert len({link.url for link in links}) == 1
        with factory() as db:
            rows = db.scalars(sa.select(TripShare).filter_by(order_id=int(order.id))).all()
            assert [str(r.id) for r in rows] == [links[0].share_id]
            passenger = d03.principal(db, ids["PASSENGER"][0])
            assert shares.revoke(db, passenger, order.id, links[0].share_id)
            assert shares.active(db, passenger, order.id, 1).total == 0
    finally:
        with factory.begin() as db:
            db.execute(sa.delete(TripShare).filter_by(order_id=int(order.id)))
            db.execute(
                sa.delete(RequestDedup).filter_by(action="trip.share", request_key="b08-same-request")
            )
        d03.cancelling(environment, order)()
