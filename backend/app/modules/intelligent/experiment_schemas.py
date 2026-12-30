"""D12/C11 public contract. Paths and executable parameters are never accepted over HTTP."""

from enum import StrEnum
from typing import Literal

from pydantic import AwareDatetime, Field, JsonValue, StrictInt, model_validator

from app.common.contracts import ContractModel, Identifier


class ExperimentType(StrEnum):
    DISPATCH = "DISPATCH"
    ETA = "ETA"
    ROUTING = "ROUTING"
    PERFORMANCE = "PERFORMANCE"
    FULL = "FULL"


class ExperimentStatus(StrEnum):
    CREATED = "CREATED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class ExperimentConfig(ContractModel):
    seeds: list[StrictInt] = Field(
        default_factory=lambda: list(range(42, 52)), min_length=10, max_length=30
    )
    size: int = Field(default=40, ge=2, le=200, strict=True)
    performance_size: int = Field(default=200, ge=2, le=200, strict=True)
    performance_repeats: Literal[30] = 30
    route_samples: int = Field(default=100, ge=100, le=1000, strict=True)

    @model_validator(mode="after")
    def distinct_seeds(self):
        if len(set(self.seeds)) != len(self.seeds) or any(
            type(seed) is not int or not 0 <= seed < 2**31 for seed in self.seeds
        ):
            raise ValueError("Seeds must be distinct integers in [0, 2**31)")
        return self


class CreateExperiment(ContractModel):
    type: ExperimentType = ExperimentType.FULL
    dataset_version: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
    config: ExperimentConfig = Field(default_factory=ExperimentConfig)


class ExperimentReceipt(ContractModel):
    run_id: Identifier
    status: ExperimentStatus


class ExperimentArtifact(ContractModel):
    name: str
    sha256: str
    bytes: int
    rows: int | None = None


class ExperimentSummary(ExperimentReceipt):
    type: ExperimentType
    dataset_version: str
    created_at: AwareDatetime
    started_at: AwareDatetime | None
    ended_at: AwareDatetime | None


class ExperimentDetail(ExperimentSummary):
    config: ExperimentConfig
    versions: dict[str, JsonValue]
    metrics: dict[str, JsonValue] | None
    artifacts: list[ExperimentArtifact]
    failure_code: str | None
    artifact: str | None = None
    rows: list[dict[str, JsonValue]] = Field(default_factory=list)
    offset: int = 0
    total_rows: int = 0
