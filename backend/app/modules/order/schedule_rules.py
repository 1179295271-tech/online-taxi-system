"""Shared reservation windows used by create, accept and dispatch."""

from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import RideOrder

BUFFER = timedelta(minutes=10)
TERMINAL = ("COMPLETED", "CANCELLED")


def overlaps(start: datetime, end: datetime, other_start: datetime, other_end: datetime) -> bool:
    # Both occupied intervals have ten minutes before/after; equality is non-overlap.
    return start - BUFFER < other_end + BUFFER and end + BUFFER > other_start - BUFFER


def conflicting(
    db: Session,
    start: datetime,
    end: datetime,
    *,
    passenger_id: int | None = None,
    driver_id: int | None = None,
    exclude: int | None = None,
) -> bool:
    query = select(RideOrder).where(RideOrder.status.not_in(TERMINAL))
    if passenger_id is not None:
        query = query.where(RideOrder.passenger_id == passenger_id)
    if driver_id is not None:
        query = query.where(RideOrder.driver_id == driver_id, RideOrder.status != "WAIT_PAYMENT")
    if exclude is not None:
        query = query.where(RideOrder.id != exclude)
    for order in db.scalars(
        query.order_by(RideOrder.id).with_for_update().execution_options(populate_existing=True)
    ):
        other_start = order.appointment_at or order.started_at or order.created_at
        if overlaps(start, end, other_start, order.estimated_end_at):
            return True
    return False
