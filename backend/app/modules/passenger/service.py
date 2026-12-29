from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.http import BusinessError
from app.modules.auth.models import UserAccount

from .models import EmergencyContact
from .schemas import Contact, ContactInput


def _query(account_id: int):
    return select(EmergencyContact).filter_by(account_id=account_id).order_by(EmergencyContact.id)


def _dto(row: EmergencyContact) -> Contact:
    return Contact(id=str(row.id), name=row.name, phone=row.phone)


def list_contacts(db: Session, account_id: int) -> list[Contact]:
    return [_dto(row) for row in db.scalars(_query(account_id))]


def _lock_owner(db: Session, account_id: int) -> None:
    # Serialize all contact writes for one account, including first creation (empty list).
    # SQLite does not implement FOR UPDATE; acquire its write lock before reading contacts.
    if db.get_bind().dialect.name == "sqlite":
        db.execute(update(UserAccount).where(UserAccount.id == account_id).values(id=UserAccount.id))
    else:
        db.execute(select(UserAccount.id).where(UserAccount.id == account_id).with_for_update())


def _locked_contacts(db: Session, account_id: int) -> list[EmergencyContact]:
    _lock_owner(db, account_id)
    # MySQL current read avoids an older repeatable-read snapshot established during auth.
    return list(db.scalars(_query(account_id).with_for_update()))


def _find(rows: list[EmergencyContact], contact_id: str) -> EmergencyContact:
    for row in rows:
        if str(row.id) == contact_id:
            return row
    raise BusinessError(404, "RESOURCE_NOT_FOUND", "联系人不存在")


def create_contact(db: Session, account_id: int, body: ContactInput) -> Contact:
    rows = _locked_contacts(db, account_id)
    # Repeating the same normalized name and phone returns the existing record.
    # Different names may share a phone; different accounts are independent.
    row = next((r for r in rows if r.name == body.name and r.phone == body.phone), None)
    if row is None:
        row = EmergencyContact(account_id=account_id, name=body.name, phone=body.phone)
        db.add(row)
        db.flush()
    result = _dto(row)
    db.commit()
    return result


def edit_contact(db: Session, account_id: int, contact_id: str, body: ContactInput) -> Contact:
    rows = _locked_contacts(db, account_id)
    row = _find(rows, contact_id)
    if any(r.id != row.id and r.name == body.name and r.phone == body.phone for r in rows):
        raise BusinessError(409, "STATE_CONFLICT", "已存在相同联系人")
    row.name = body.name
    row.phone = body.phone
    result = _dto(row)
    db.commit()
    return result


def delete_contact(db: Session, account_id: int, contact_id: str) -> bool:
    row = _find(_locked_contacts(db, account_id), contact_id)
    db.delete(row)
    db.commit()
    return True
