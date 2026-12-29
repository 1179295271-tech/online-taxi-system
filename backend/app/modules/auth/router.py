from typing import Annotated

from fastapi import APIRouter, Depends, Request

from app.core.dependencies import DB, User
from app.core.http import Result, error_responses, ok
from app.integrations.sms.adapter import get_sms_port

from . import registration, service
from .contracts import SmsChallengeInfo, SmsPort, SmsRequest
from .schemas import Credentials, Profile, RegisteredAccount, Registration, SessionInfo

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
def me(request: Request, user: User):
    a = user.account
    return ok(
        request,
        Profile(
            id=str(a.id),
            role=a.role,
            display_name=a.display_name,
            phone=a.phone[:3] + "****" + a.phone[-4:],
            identity_status=a.identity_status,
        ),
    )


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
