"""A01 contracts for consumer tests. A02/A03 provide the SMS and file implementations."""

from contextlib import AbstractContextManager
from typing import BinaryIO, Literal, Protocol

from pydantic import BaseModel, Field, SecretStr
from sqlalchemy.orm import Session

from .service import Principal


class SmsRecipient(BaseModel):
    phone: str = Field(pattern=r"^1[0-9]{10}$")
    request_id: str = Field(min_length=1)


class SmsRequest(SmsRecipient):
    purpose: Literal["REGISTER"]


class PhoneChangeSms(SmsRecipient):
    purpose: Literal["CHANGE_PHONE"] = "CHANGE_PHONE"


class SmsChallengeInfo(BaseModel):
    challenge_id: str
    expires_in: int = Field(gt=0, le=300)
    test_code: str | None = None


class SmsPort(Protocol):
    def send(self, request: SmsRequest | PhoneChangeSms, code: SecretStr) -> None:
        """Deliver the generated code or raise PROVIDER_UNAVAILABLE."""


class VerificationService(Protocol):
    def consume(self, db: Session, phone: str, purpose: str, challenge_id: str, code: SecretStr) -> None:
        """Consume once in the caller's registration transaction."""


class PrivateFileInfo(BaseModel):
    file_id: str
    mime_type: Literal["image/jpeg", "image/png", "application/pdf"]
    size_bytes: int = Field(gt=0, le=5 * 1024 * 1024)


class PrivateFileService(Protocol):
    def get_owned(
        self, db: Session, principal: Principal, file_id: str, purpose: str
    ) -> PrivateFileInfo:
        """Resolve a file for attachment by its owner within the requested business purpose."""

    def open_authorized(
        self, db: Session, principal: Principal, file_id: str, purpose: str
    ) -> AbstractContextManager[BinaryIO]:
        """Open an owned file or a file within the reviewer's authorized case."""
