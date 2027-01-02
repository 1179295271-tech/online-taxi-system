"""Read-only service scores for order and driver cards; no individual reviews."""

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.modules.order.modes import simulated_order_ids

from .models import Review


def mean_score(total: int | Decimal, count: int) -> Decimal:
    return (Decimal(total) / count).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def driver_scores(db: Session, driver_id: int) -> dict[bool, str]:
    scores = (
        select(Review.score, Review.order_id.in_(simulated_order_ids()).label("simulation"))
        .where(Review.driver_id == driver_id)
        .subquery()
    )
    rows = db.execute(
        select(scores.c.simulation, func.sum(scores.c.score), func.count()).group_by(scores.c.simulation)
    )
    return {bool(simulation): str(mean_score(total, count)) for simulation, total, count in rows}
