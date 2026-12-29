"""Error shape fixtures scoped to D01 until A01 publishes the common error model."""

from typing import Literal

from app.common.contracts import ContractModel


class IdempotencyConflictError(ContractModel):
    code: Literal["IDEMPOTENCY_CONFLICT"]
    message: str
    details: None
    trace_id: str


class IdempotencyConflictResponse(ContractModel):
    error: IdempotencyConflictError
