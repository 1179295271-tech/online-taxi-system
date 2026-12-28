from typing import Annotated

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.db.session import get_db
from app.modules.auth.schemas import Role
from app.modules.auth.service import Principal, resolve

DB = Annotated[Session, Depends(get_db)]
bearer = HTTPBearer(auto_error=False)


def current(db: DB, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
    if not credentials:
        raise BusinessError(401, "SESSION_EXPIRED", "请先登录")
    return resolve(db, credentials.credentials)


User = Annotated[Principal, Depends(current)]


def require(*roles: Role):
    def guard(principal: User):
        if principal.account.role not in roles:
            raise BusinessError(403, "FORBIDDEN", "当前角色没有操作权限")
        return principal.account

    return guard
