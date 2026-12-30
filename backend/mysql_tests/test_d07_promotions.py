"""Independent MySQL connections contend for one shared promotion, then reuse a release."""

from datetime import UTC, datetime, timedelta
from time import sleep
from uuid import uuid4

import pytest
import test_d03_concurrency as d03
from sqlalchemy import func, select

from app.core.http import BusinessError
from app.modules.admin.models import Promotion, PromotionVersion
from app.modules.order import service
from app.modules.order.models import PromotionHold, PromotionQuota


@pytest.mark.parametrize("limit", ["activity", "passenger"])
def test_last_slot_has_one_winner_and_can_be_rebooked_after_cancel(environment, limit):
    factory, accounts = environment
    now = datetime.now(UTC).replace(tzinfo=None)
    with factory.begin() as db:
        activity = Promotion(
            code=uuid4().hex, name="D07 quota", total_quota=1 if limit == "activity" else 8
        )
        db.add(activity)
        db.flush()
        version = PromotionVersion(
            promotion_id=activity.id,
            version_no=1,
            min_fare=0,
            discount_amount=5,
            valid_from=now - timedelta(days=1),
            valid_until=now + timedelta(days=1),
        )
        db.add(version)
        db.flush()
        activity_id, version_id = activity.id, version.id

    def booking(index, slot):
        appointment = (
            now.replace(tzinfo=UTC, microsecond=0) + timedelta(hours=slot + 1)
            if limit == "passenger"
            else None
        )
        body = d03.quoted(
            environment, index, promotion_version_id=str(version_id), appointment=appointment
        )
        key = uuid4().hex

        def invoke():
            for attempt in range(5):
                with factory() as db:
                    actor = d03.principal(db, accounts["PASSENGER"][index])
                    try:
                        return service.create(db, actor, body, key)
                    except BusinessError as exc:
                        if exc.code != "REQUEST_IN_PROGRESS" or attempt == 4:
                            raise
                # Release the connection before retrying the same idempotent command.
                # Stagger contenders so their retries do not repeatedly collide.
                sleep(0.02 * (2**attempt) + 0.01 * slot)

        return invoke

    contenders = list(range(24, 32)) if limit == "activity" else [24] * 8
    commands = [booking(index, slot) for slot, index in enumerate(contenders)]
    results = d03.run_race(commands)
    winners = [
        (i, result)
        for i, result in zip(contenders, results, strict=True)
        if not isinstance(result, BusinessError)
    ]
    assert len(winners) == 1, results
    denied = [
        i
        for i, result in enumerate(results)
        if isinstance(result, BusinessError) and result.code == "PROMOTION_UNAVAILABLE"
    ]
    assert len(denied) == len(contenders) - 1, [
        result.code if isinstance(result, BusinessError) else "CREATED" for result in results
    ]
    winner, order = winners[0]
    with factory() as db:
        assert db.get(Promotion, activity_id).reserved_count == 1
        assert (
            db.scalar(
                select(func.sum(PromotionQuota.reserved_count)).filter_by(promotion_id=activity_id)
            )
            == 1
        )
        assert (
            db.scalar(select(func.count(PromotionHold.id)).filter_by(promotion_version_id=version_id))
            == 1
        )
    d03.cancelling(environment, order, winner)()
    retried = commands[denied[0]]()
    assert retried.promotion_version_id == str(version_id)
    with factory() as db:
        holds = db.scalars(select(PromotionHold.status).filter_by(promotion_version_id=version_id)).all()
        assert sorted(holds) == ["RELEASED", "RESERVED"]
        row = db.get(Promotion, activity_id)
        assert (row.reserved_count, row.used_count) == (1, 0)
    d03.cancelling(environment, retried, contenders[denied[0]])()
