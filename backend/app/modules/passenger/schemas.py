from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints


class Contact(BaseModel):
    id: str
    name: str
    phone: str


class ContactInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
    phone: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^1[0-9]{10}$")]
