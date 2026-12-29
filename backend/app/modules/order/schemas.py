from enum import StrEnum

from pydantic import BaseModel


class OrderStatus(StrEnum):
    SCHEDULED = "SCHEDULED"
    DISPATCHING = "DISPATCHING"
    OFFERED = "OFFERED"
    ACCEPTED = "ACCEPTED"
    ARRIVED = "ARRIVED"
    IN_TRIP = "IN_TRIP"
    WAIT_PAYMENT = "WAIT_PAYMENT"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class OrderSummary(BaseModel):
    id: str
    order_no: str
    status: OrderStatus
    version: int
    actual_fare: str | None
