"""C06 司机收入读取：从 settlement_entry 汇总收入/冲正/净额与流水分页（消费 D05 支付事实）。"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import test_d04_trip as d04
import test_d05_payment as d05
from sqlalchemy import delete, select

from app.db.session import SessionLocal
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.auth.service import digest
from app.modules.driver.models import DriverProfile
from app.modules.order.models import SettlementEntry

actors = d04.actors
clock = d04.clock
channel = d05.channel
frozen = d05.frozen
client = d04.client
API = d04.API


def income(actor, **params):
    return client.get(API + "/drivers/me/income", headers=actor, params=params)


def test_income_summary_entries_refund_and_range(actors, frozen, channel):
    empty = income(actors["DRIVER"])
    assert empty.status_code == 200, empty.text
    data = empty.json()["data"]
    assert data["summary"] == {
        "total_income": "0.00",
        "total_refund": "0.00",
        "net_income": "0.00",
        "entry_count": 0,
    }
    assert data["entries"] == {"items": [], "page": 1, "page_size": 20, "total": 0}
    assert data["from_at"] is None and data["to_at"] is None
    paid = d05.pay(actors, frozen)
    assert paid.status_code == 201, paid.text
    payment = paid.json()["data"]
    assert payment["status"] == "SUCCEEDED"
    data = income(actors["DRIVER"]).json()["data"]
    assert data["summary"] == {
        "total_income": payment["amount"],
        "total_refund": "0.00",
        "net_income": payment["amount"],
        "entry_count": 1,
    }
    item = data["entries"]["items"][0]
    assert item["order_id"] == frozen["id"] and item["order_no"] == frozen["order_no"]
    assert item["entry_type"] == "INCOME" and item["amount"] == payment["amount"]
    assert item["occurred_at"]
    with SessionLocal.begin() as db:
        entry = db.scalar(select(SettlementEntry).filter_by(order_id=int(frozen["id"])))
        driver_id, occurred = entry.driver_id, entry.occurred_at
        # D08 尚未合入：直接写入一笔退款冲正流水（负数）验证汇总与展示。
        db.add(
            SettlementEntry(
                order_id=int(frozen["id"]),
                driver_id=driver_id,
                entry_type="REFUND",
                reference_id=900001,
                amount=Decimal("-3.00"),
                occurred_at=occurred + timedelta(seconds=1),
            )
        )
    data = income(actors["DRIVER"]).json()["data"]
    net = Decimal(payment["amount"]) - Decimal("3.00")
    assert data["summary"] == {
        "total_income": payment["amount"],
        "total_refund": "3.00",
        "net_income": f"{net:.2f}",
        "entry_count": 2,
    }
    assert [(i["entry_type"], i["amount"]) for i in data["entries"]["items"]] == [
        ("REFUND", "-3.00"),
        ("INCOME", payment["amount"]),
    ]
    # 时间区间 [from, to) 左闭右开
    at = occurred.replace(tzinfo=UTC)
    income_only = income(
        actors["DRIVER"],
        **{
            "from": (at - timedelta(seconds=1)).isoformat(),
            "to": (at + timedelta(milliseconds=500)).isoformat(),
        },
    ).json()["data"]
    assert income_only["entries"]["total"] == 1
    assert income_only["entries"]["items"][0]["entry_type"] == "INCOME"
    assert income_only["from_at"] is not None and income_only["to_at"] is not None
    before = income(actors["DRIVER"], to=at.isoformat()).json()["data"]
    assert before["entries"]["total"] == 0 and before["summary"]["entry_count"] == 0
    assert before["summary"]["net_income"] == "0.00"
    # 汇总按整个区间统计，不随分页变化
    paged = income(actors["DRIVER"], page=2, page_size=1).json()["data"]
    assert paged["entries"]["page"] == 2 and paged["entries"]["total"] == 2
    assert [i["entry_type"] for i in paged["entries"]["items"]] == ["INCOME"]
    assert paged["summary"]["entry_count"] == 2
    # 区间与权限
    same = income(actors["DRIVER"], **{"from": at.isoformat(), "to": at.isoformat()})
    assert same.status_code == 422 and same.json()["error"]["code"] == "INVALID_ARGUMENT"
    assert income(actors["DRIVER"], **{"from": "bad"}).status_code == 422
    assert income(actors["PASSENGER"]).status_code == 403
    assert income(actors["ADMIN"]).status_code == 403
    assert income({}).status_code == 401


def test_other_driver_sees_only_own_empty_income(actors, frozen, channel):
    """AC-07：收入流水只返回本人数据，其他司机看不到本轮司机的收入。"""
    paid = d05.pay(actors, frozen)
    assert paid.status_code == 201, paid.text
    payment = paid.json()["data"]
    assert income(actors["DRIVER"]).json()["data"]["summary"]["total_income"] == payment["amount"]
    phone = "198" + str(uuid4().int)[:8]
    token = uuid4().hex
    with SessionLocal.begin() as db:
        account = UserAccount(
            phone=phone,
            password_hash="test-only",
            role="DRIVER",
            display_name="其他司机",
            identity_status="PENDING",
        )
        db.add(account)
        db.flush()
        profile = DriverProfile(account_id=account.id)
        db.add(profile)
        db.flush()
        db.add(
            AuthSession(
                account_id=account.id,
                session_version=0,
                token_digest=digest(token),
                expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
            )
        )
        account_id, profile_id = account.id, profile.id
    try:
        other = {"Authorization": "Bearer " + token}
        data = income(other).json()["data"]
        assert data["summary"] == {
            "total_income": "0.00",
            "total_refund": "0.00",
            "net_income": "0.00",
            "entry_count": 0,
        }
        assert data["entries"] == {"items": [], "page": 1, "page_size": 20, "total": 0}
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(AuthSession).where(AuthSession.token_digest == digest(token)))
            db.execute(delete(DriverProfile).where(DriverProfile.id == profile_id))
            db.execute(delete(UserAccount).where(UserAccount.id == account_id))
