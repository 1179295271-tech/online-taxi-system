from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.core.dependencies import DB, Role, require
from app.core.http import Result, ok

from .models import EmergencyContact

access = Depends(require(Role.PASSENGER))
router = APIRouter(tags=["乘客业务"])


class Contact(BaseModel):
    id: str
    name: str
    phone: str


@router.get("/me/contacts", response_model=Result[list[Contact]], summary="我的紧急联系人")
def contacts(request: Request, db: DB, account=access):
    rows = db.scalars(select(EmergencyContact).filter_by(account_id=account.id))
    return ok(request, [Contact(id=str(row.id), name=row.name, phone=row.phone) for row in rows])
