import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, Field, SecretStr, StringConstraints, field_validator, model_validator

from app.common.contracts import ContractModel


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


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]
FilePurpose = Literal["IDENTITY", "PORTRAIT", "AVATAR", "DRIVING", "VEHICLE", "EVIDENCE"]
FileId = Annotated[str, Field(pattern=r"^[1-9][0-9]{0,17}$")]
DocumentType = Literal["RESIDENT_ID", "HK_MACAO_PERMIT", "TAIWAN_PERMIT", "PASSPORT", "OTHER"]


class PhoneChange(ContractModel):
    phone: str = Field(pattern=r"^1[0-9]{10}$")
    challenge_id: FileId
    code: SecretStr = Field(min_length=6, max_length=6)


class ProfileUpdate(ContractModel):
    phone_change: PhoneChange | None = None
    display_name: Name | None = None
    avatar_file_id: FileId | None = None

    @model_validator(mode="after")
    def require_change(self):
        if self.display_name is None and self.avatar_file_id is None and self.phone_change is None:
            raise ValueError("请填写需要修改的资料")
        return self


class IdentitySubmission(ContractModel):
    real_name: Annotated[
        str, StringConstraints(min_length=2, max_length=64, pattern=r"^\p{Script=Han}+$")
    ]
    document_type: DocumentType
    document_number: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)
    ]
    file_id: FileId
    back_file_id: FileId
    portrait_file_id: FileId | None = None
    driving_file_id: FileId | None = None
    vehicle_file_id: FileId | None = None

    @model_validator(mode="after")
    def validate_document(self):
        if self.document_type == "RESIDENT_ID" and not re.fullmatch(
            r"[0-9]{17}[0-9Xx]", self.document_number
        ):
            raise ValueError("请输入18位居民身份证号码")
        if self.file_id == self.back_file_id:
            raise ValueError("请分别上传证件正反面")
        return self


class IdentityReview(BaseModel):
    submission_id: str
    status: Literal["PENDING", "APPROVED", "REJECTED"]
    opinion: str | None = None


class Profile(BaseModel):
    employee_no: str | None = None
    department: str | None = None
    id: str
    role: Role
    display_name: str
    phone: str
    identity_status: str
    identity_review: IdentityReview | None = None
    avatar_file_id: str | None = None
    identity_details_complete: bool = False


class IdentityInfo(BaseModel):
    account_id: str
    role: Role
    identity_status: str


REGISTRATION_PASSWORD_PATTERN = r"""^[A-Za-z0-9.,;:!?'"()_-]+$"""


class Registration(Credentials):
    password: SecretStr = Field(
        min_length=6, max_length=16, json_schema_extra={"pattern": REGISTRATION_PASSWORD_PATTERN}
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
