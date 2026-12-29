import re
from datetime import datetime
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, SecretStr, field_validator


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


REGISTRATION_PASSWORD_PATTERN = r"""^[A-Za-z0-9.,;:!?'"()_-]+$"""


class Registration(Credentials):
    password: SecretStr = Field(
        min_length=6, max_length=128, json_schema_extra={"pattern": REGISTRATION_PASSWORD_PATTERN}
    )
    role: Literal["PASSENGER", "DRIVER"]
    challenge_id: str = Field(pattern=r"^[1-9][0-9]{0,17}$")
    code: SecretStr = Field(min_length=6, max_length=6)

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: SecretStr) -> SecretStr:
        if not re.fullmatch(REGISTRATION_PASSWORD_PATTERN, value.get_secret_value()):
            raise ValueError("密码只能使用英文字母、数字和指定的半角英文标点")
        return value


class RegisteredAccount(BaseModel):
    account_id: str
