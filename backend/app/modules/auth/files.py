import hashlib
from io import BytesIO
from typing import BinaryIO
from uuid import uuid4

from fastapi import UploadFile
from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PyPdfError
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.http import BusinessError
from app.modules.admin.models import ServiceTicket, TicketEvent
from app.modules.driver.models import QualificationSubmission

from .contracts import PrivateFileInfo
from .models import IdentityDocument, PrivateFile
from .schemas import FilePurpose
from .service import IdentityService, Principal

MAX_BYTES = 5 * 1024 * 1024
MIME = {"JPEG": "image/jpeg", "PNG": "image/png"}


def unavailable() -> BusinessError:
    return BusinessError(404, "RESOURCE_NOT_FOUND", "资源不存在")


def metadata(row: PrivateFile) -> PrivateFileInfo:
    return PrivateFileInfo(file_id=str(row.id), mime_type=row.mime_type, size_bytes=row.size_bytes)


def document_mime(data: bytes, purpose: FilePurpose) -> str:
    if purpose in ("IDENTITY", "DRIVING", "VEHICLE") and data.startswith(b"%PDF-"):
        try:
            reader = PdfReader(BytesIO(data), strict=True)
            if reader.is_encrypted or not reader.get_num_pages():
                raise ValueError("encrypted or empty PDF")
        except (PyPdfError, ValueError, TypeError, KeyError, IndexError, RecursionError, OSError):
            raise BusinessError(422, "INVALID_FILE", "请选择可打开且未加密的 PDF 证件") from None
        return "application/pdf"
    try:
        with Image.open(BytesIO(data), formats=list(MIME)) as image:
            mime = MIME[image.format]
            image.verify()
        with Image.open(BytesIO(data), formats=list(MIME)) as image:
            frames = getattr(image, "n_frames", 1)
            if image.width * image.height * frames > Image.MAX_IMAGE_PIXELS:
                raise ValueError("decoded image exceeds pixel budget")
            for index in range(frames):
                image.seek(index)
                image.load()
        return mime
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise BusinessError(422, "INVALID_FILE", "图片无法安全解码，请选择 JPG 或 PNG 图片") from None


def save(db: Session, principal: Principal, purpose: FilePurpose, upload: UploadFile) -> PrivateFileInfo:
    if purpose in ("PORTRAIT", "DRIVING", "VEHICLE") and principal.account.role != "DRIVER":
        raise BusinessError(403, "FORBIDDEN", "仅司机可上传实名与资质材料")
    if purpose == "IDENTITY" and principal.account.role not in ("DRIVER", "PASSENGER"):
        raise BusinessError(403, "FORBIDDEN", "仅乘客和司机可上传实名认证材料")
    data = upload.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise BusinessError(413, "FILE_TOO_LARGE", "文件不能超过 5 MiB")
    mime = document_mime(data, purpose)
    key = f"{purpose}/{uuid4().hex}"
    path = settings.private_file_root / key
    path.parent.mkdir(parents=True, exist_ok=True)
    row = PrivateFile(
        owner_id=principal.account.id,
        storage_key=key,
        mime_type=mime,
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
    )
    stream = path.open("xb")
    try:
        with stream:
            stream.write(data)
        db.add(row)
        db.flush()
        result = metadata(row)
        db.commit()
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return result


def lookup(db: Session, file_id: str) -> PrivateFile:
    if not file_id.isascii() or not file_id.isdecimal() or len(file_id) > 18:
        raise unavailable()
    row = db.get(PrivateFile, int(file_id))
    if not row:
        raise unavailable()
    return row


def get_owned(db: Session, principal: Principal, file_id: str, purpose: str) -> PrivateFileInfo:
    IdentityService.require_active(db, principal)
    row = lookup(db, file_id)
    if row.owner_id != principal.account.id or not row.storage_key.startswith(purpose + "/"):
        raise unavailable()
    return metadata(row)


def authorized_file(db: Session, principal: Principal, file_id: str) -> PrivateFile:
    account = IdentityService.require_active(db, principal).account
    row = lookup(db, file_id)
    if row.owner_id == account.id:
        return row
    if account.role == "ADMIN":
        if row.storage_key.startswith("EVIDENCE/"):
            query = (
                select(TicketEvent.id)
                .join(ServiceTicket, TicketEvent.ticket_id == ServiceTicket.id)
                .where(TicketEvent.file_id == row.id, ServiceTicket.handler_id == account.id)
            )
        elif row.storage_key.partition("/")[0] in {"IDENTITY", "PORTRAIT", "DRIVING", "VEHICLE"}:
            query = (
                select(QualificationSubmission.id)
                .outerjoin(
                    IdentityDocument, IdentityDocument.submission_id == QualificationSubmission.id
                )
                .where(
                    QualificationSubmission.reviewer_id == account.id,
                    QualificationSubmission.account_id == row.owner_id,
                    or_(
                        QualificationSubmission.file_id == row.id,
                        IdentityDocument.back_file_id == row.id,
                        IdentityDocument.portrait_file_id == row.id,
                        IdentityDocument.driving_file_id == row.id,
                        IdentityDocument.vehicle_file_id == row.id,
                    ),
                )
            )
        else:
            raise unavailable()
        if db.scalar(query.limit(1)) is not None:
            return row
    raise unavailable()


def open_file(row: PrivateFile) -> BinaryIO:
    try:
        return (settings.private_file_root / row.storage_key).open("rb")
    except FileNotFoundError:
        raise unavailable() from None


def open_authorized(db: Session, principal: Principal, file_id: str, purpose: str) -> BinaryIO:
    row = authorized_file(db, principal, file_id)
    if not row.storage_key.startswith(purpose + "/"):
        raise unavailable()
    return open_file(row)
