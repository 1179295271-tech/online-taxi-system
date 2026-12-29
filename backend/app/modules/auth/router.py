from fastapi import APIRouter, Request

from app.core.dependencies import DB, User
from app.core.http import Result, error_responses, ok

from . import service
from .schemas import Credentials, Profile, SessionInfo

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
