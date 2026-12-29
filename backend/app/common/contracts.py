"""D01 wire conventions. Inputs reject fields outside the agreed contract."""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

Identifier = Annotated[str, StringConstraints(strict=True, pattern=r"^[1-9][0-9]{0,19}$")]
Money = Annotated[str, StringConstraints(strict=True, pattern=r"^(0|[1-9][0-9]*)\.[0-9]{2}$")]
SignedMoney = Annotated[str, StringConstraints(strict=True, pattern=r"^-?(0|[1-9][0-9]*)\.[0-9]{2}$")]
NonNegativeNumber = Annotated[float, Field(ge=0, allow_inf_nan=False, strict=True)]
Version = Annotated[int, Field(ge=0, strict=True)]
IdempotencyKey = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=100, pattern=r"^[A-Za-z0-9._:-]+$")
]


class ContractModel(BaseModel):
    model_config = ConfigDict(extra="forbid")
