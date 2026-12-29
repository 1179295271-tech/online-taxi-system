"""Apply a staff assignment from the server, outside the self-service HTTP API."""

import argparse

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db.session import SessionLocal
from app.modules.auth.models import AdminStaff, UserAccount


def assign(db: Session, account_id: int, department: str, employee_no: str | None = None) -> None:
    account = db.scalar(select(UserAccount).filter_by(id=account_id, role="ADMIN").with_for_update())
    if account is None:
        raise ValueError("找不到对应的管理员账户")
    department = department.strip()
    if not 1 <= len(department) <= 64:
        raise ValueError("所属部门须为 1 至 64 个字符")
    default_no = f"ADM-{account_id:06d}"
    if employee_no is not None:
        employee_no = employee_no.strip()
        if not 1 <= len(employee_no) <= 32:
            raise ValueError("工号须为 1 至 32 个字符")
        if employee_no.upper().startswith("ADM-") and employee_no != default_no:
            raise ValueError("ADM- 前缀由系统按账户编号分配")
    row = db.get(AdminStaff, account_id)
    if row is None:
        row = AdminStaff(account_id=account_id, employee_no=default_no)
        db.add(row)
    row.department = department
    if employee_no is not None:
        row.employee_no = employee_no
    try:
        db.flush()
    except IntegrityError as exc:
        raise ValueError("工号已被占用") from exc


def main() -> None:
    parser = argparse.ArgumentParser(description="维护系统预置的管理员职工资料")
    parser.add_argument("account_id", type=int)
    parser.add_argument("--department", required=True)
    parser.add_argument("--employee-no")
    args = parser.parse_args()
    try:
        with SessionLocal.begin() as db:
            assign(db, args.account_id, args.department, args.employee_no)
    except ValueError as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
