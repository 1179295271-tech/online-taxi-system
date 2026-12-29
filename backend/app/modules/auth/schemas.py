from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, SecretStr


class Role(StrEnum):
    PASSENGER = "PASSENGER"
    DRIVER = "DRIVER"
    ADMIN = "ADMIN"


class Credentials(BaseModel):
    phone: str = Field(pattern=r"^1[0-9]{10}$")
    password: SecretStr = Field(min_length=1, max_length=128)


class SessionInfo(BaseModel):
    access_token: str
    expires_at: datetime
    role: Role


class Profile(BaseModel):
    id: str
    role: Role
    display_name: str
    phone: str
    identity_status: str


class IdentityInfo(BaseModel):
    account_id: str
    role: Role
    identity_status: str
