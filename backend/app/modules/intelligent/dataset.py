"""C10/D11 handoff schema. Data generation and training are later tasks."""

from pydantic import AwareDatetime, Field, model_validator

from app.common.contracts import ContractModel, Identifier, NonNegativeNumber

from .schemas import SegmentType


class TrajectorySample(ContractModel):
    trajectory_id: str = Field(min_length=1, max_length=100)
    batch_id: str = Field(min_length=1, max_length=100)
    network_version: str = Field(min_length=1, max_length=64)
    simulator_version: str = Field(min_length=1, max_length=64)
    random_seed: int = Field(ge=0, strict=True)
    segment_type: SegmentType
    edge_ids: list[Identifier]
    departure_at: AwareDatetime
    arrived_at: AwareDatetime
    actual_distance_m: NonNegativeNumber
    actual_duration_s: NonNegativeNumber

    @model_validator(mode="after")
    def observed_duration(self):
        seconds = (self.arrived_at - self.departure_at).total_seconds()
        if seconds < 0 or abs(seconds - self.actual_duration_s) > 0.001:
            raise ValueError("Observed duration must agree with the segment's business clock")
        return self
