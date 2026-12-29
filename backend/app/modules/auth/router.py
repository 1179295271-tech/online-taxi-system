from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, Response, UploadFile

from app.core.dependencies import DB, User, require
from app.core.http import Result, error_responses, ok
from app.integrations.sms.adapter import get_sms_port

from . import files, profile, registration, service
from .contracts import PhoneChangeSms, PrivateFileInfo, SmsChallengeInfo, SmsPort, SmsRequest
from .models import UserAccount
from .schemas import (
    Credentials,
    FilePurpose,
    IdentityReview,
    IdentitySubmission,
    Profile,
    ProfileUpdate,
    RegisteredAccount,
    Registration,
    Role,
    SessionInfo,
)

router = APIRouter(tags=["公共账户与认证"])


@router.post(
    "/auth/login",
    responses=error_responses(422),
    response_model=Result[SessionInfo],
    summary="登录并建立会话",
)
def login(request: Request, db: DB, body: Credentials):
    return ok(request, service.login(db, body))


@router.post("/auth/logout", response_model=Result[bool], summary="撤销当前会话")
def logout(request: Request, db: DB, user: User):
    user.session.revoked_at = service.utcnow()
    db.commit()
    return ok(request, True)


@router.get("/me", response_model=Result[Profile], summary="当前账户")
def me(request: Request, db: DB, user: User):
    return ok(request, profile.snapshot(db, user.account))


@router.patch(
    "/me",
    response_model=Result[Profile],
    responses=error_responses(403, 404, 409, 422),
    summary="修改本人昵称、头像或已验证的手机号",
)
def edit_profile(request: Request, db: DB, user: User, body: ProfileUpdate):
    return ok(request, profile.edit(db, user, body))


@router.post(
    "/files",
    response_model=Result[PrivateFileInfo],
    responses=error_responses(403, 413, 422),
    summary="上传私有材料",
)
def upload_file(
    request: Request, db: DB, user: User, purpose: Annotated[FilePurpose, Form()], file: UploadFile
):
    return ok(request, files.save(db, user, purpose, file))


@router.get(
    "/files/{id}",
    response_class=Response,
    responses={
        **error_responses(404, 422),
        200: {
            "content": {
                mime: {"schema": {"type": "string", "format": "binary"}}
                for mime in (*files.MIME.values(), "application/pdf")
            }
        },
    },
    summary="读取本人或获授权的材料",
)
def read_file(id: str, db: DB, user: User):
    row = files.authorized_file(db, user, id)
    with files.open_file(row) as stream:
        return Response(
            content=stream.read(),
            media_type=row.mime_type,
            headers={
                "X-Content-Type-Options": "nosniff",
                **({"Content-Disposition": "attachment"} if row.mime_type == "application/pdf" else {}),
            },
        )


@router.post(
    "/me/identity",
    response_model=Result[IdentityReview],
    responses=error_responses(403, 404, 409, 422),
    summary="司乘提交证件供人工审核",
)
def submit_identity(request: Request, db: DB, user: User, body: IdentitySubmission):
    return ok(request, profile.submit(db, user, body))


@router.post(
    "/me/phone/sms",
    response_model=Result[SmsChallengeInfo],
    response_model_exclude_none=True,
    responses=error_responses(401, 403, 409, 422, 429, 503),
    summary="向新手机号发送换绑验证码",
)
def send_phone_change_sms(
    request: Request,
    db: DB,
    account: Annotated[UserAccount, Depends(require(Role.PASSENGER, Role.DRIVER))],
    body: PhoneChangeSms,
    port: Annotated[SmsPort, Depends(get_sms_port)],
):
    return ok(request, registration.issue(db, body, port, account.id))


@router.post(
    "/auth/sms",
    response_model=Result[SmsChallengeInfo],
    response_model_exclude_none=True,
    responses=error_responses(409, 422, 429),
    summary="申请注册验证码",
)
def send_sms(
    request: Request, db: DB, body: SmsRequest, port: Annotated[SmsPort, Depends(get_sms_port)]
):
    return ok(request, registration.issue(db, body, port))


@router.post(
    "/auth/register",
    status_code=201,
    response_model=Result[RegisteredAccount],
    responses=error_responses(409, 422),
    summary="注册乘客或司机账户",
)
def register(request: Request, db: DB, body: Registration):
    return ok(request, registration.register(db, body))
