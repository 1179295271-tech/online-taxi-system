"""C09 后台订单监控与运营报表：筛选、状态轨迹、异常标记与报表口径。"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
import test_d03_orders as d03
import test_d04_trip as d04
import test_d05_payment as d05
from sqlalchemy import delete, select, update

from app.db.session import SessionLocal
from app.modules.admin.models import AuditEvent, ServiceTicket, TicketEvent, VehicleType
from app.modules.order.models import RideOrder, SettlementEntry

actors = d03.actors
clock = d04.clock
channel = d05.channel
frozen = d05.frozen
client = d03.client
API = d03.API


@pytest.fixture
def cleanup():
    yield
    with SessionLocal.begin() as db:
        db.execute(delete(TicketEvent))
        db.execute(delete(ServiceTicket))
        db.execute(delete(AuditEvent).where(AuditEvent.object_type == "SERVICE_TICKET"))


def report_range():
    now = datetime.now(UTC)
    return {
        "from": (now - timedelta(hours=1)).isoformat(),
        "to": (now + timedelta(hours=1)).isoformat(),
    }


def test_admin_order_monitoring_filters_history_and_abnormal(actors, clock, cleanup):
    order = d04.started(actors)
    r = client.get(API + "/admin/orders", headers=actors["ADMIN"])
    assert r.status_code == 200, r.text
    listing = r.json()["data"]
    item = next(row for row in listing["items"] if row["id"] == order["id"])
    assert item["order_no"] == order["order_no"]
    assert item["status"] == "IN_TRIP" and item["display_status"] == "行程中"
    assert item["order_type"] == "IMMEDIATE" and item["version"] == order["version"]
    assert item["passenger_id"] == str(actors["ids"][0]) and item["passenger_name"]
    assert item["driver_id"] == str(actors["ids"][2]) and item["driver_name"]
    assert item["vehicle_plate"] and item["vehicle_type_id"]
    assert item["estimated_fare"] == order["estimated_fare"]
    assert item["actual_fare"] is None and item["billing_status"] == "OBSERVING"
    assert item["payment_status"] is None and item["payment_id"] is None
    assert item["open_tickets"] == 0
    assert [log["event"] for log in item["status_history"]] == [
        "CREATE",
        "ACCEPT",
        "ARRIVE",
        "START",
    ]
    assert [log["to_status"] for log in item["status_history"]] == [
        "DISPATCHING",
        "ACCEPTED",
        "ARRIVED",
        "IN_TRIP",
    ]
    assert item["status_history"][0]["from_status"] is None
    # 筛选
    only_trip = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"status": "IN_TRIP"}
    ).json()["data"]
    assert order["id"] in [row["id"] for row in only_trip["items"]]
    completed = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"status": "COMPLETED"}
    ).json()["data"]
    assert order["id"] not in [row["id"] for row in completed["items"]]
    by_no = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"order_no": order["order_no"]}
    ).json()["data"]
    assert [row["id"] for row in by_no["items"]] == [order["id"]]
    none = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"order_no": "NOPE"}
    ).json()["data"]
    assert none["total"] == 0
    by_id = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"order_id": order["id"]}
    ).json()["data"]
    assert [row["id"] for row in by_id["items"]] == [order["id"]]
    bad_id = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"order_id": "bad"}
    ).json()["data"]
    assert bad_id["total"] == 0
    in_range = client.get(API + "/admin/orders", headers=actors["ADMIN"], params=report_range()).json()[
        "data"
    ]
    assert order["id"] in [row["id"] for row in in_range["items"]]
    now = datetime.now(UTC)
    future = client.get(
        API + "/admin/orders",
        headers=actors["ADMIN"],
        params={
            "from": (now + timedelta(hours=1)).isoformat(),
            "to": (now + timedelta(hours=2)).isoformat(),
        },
    ).json()["data"]
    assert order["id"] not in [row["id"] for row in future["items"]]
    bad_range = client.get(
        API + "/admin/orders",
        headers=actors["ADMIN"],
        params={"from": now.isoformat(), "to": now.isoformat()},
    )
    assert bad_range.status_code == 422 and bad_range.json()["error"]["code"] == "INVALID_ARGUMENT"
    assert (
        client.get(
            API + "/admin/orders", headers=actors["ADMIN"], params={"status": "BOGUS"}
        ).status_code
        == 422
    )
    # 异常：未结工单或观测待核查
    clean = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"abnormal": "true"}
    ).json()["data"]
    assert order["id"] not in [row["id"] for row in clean["items"]]
    ticket = client.post(
        API + "/tickets",
        headers=actors["DRIVER"],
        json={"order_id": order["id"], "ticket_type": "COMPLAINT", "content": "乘客投诉"},
    )
    assert ticket.status_code == 201, ticket.text
    flagged = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"abnormal": "true"}
    ).json()["data"]
    flagged_item = next(row for row in flagged["items"] if row["id"] == order["id"])
    assert flagged_item["open_tickets"] == 1
    normal = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"abnormal": "false"}
    ).json()["data"]
    assert order["id"] not in [row["id"] for row in normal["items"]]
    # 只有待核查观测（无工单）也算异常
    with SessionLocal.begin() as db:
        db.execute(delete(TicketEvent))
        db.execute(delete(ServiceTicket))
        db.execute(
            update(RideOrder)
            .where(RideOrder.id == int(order["id"]))
            .values(billing_status="REVIEW_REQUIRED", billing_review_reason="IMPLAUSIBLE_SPEED")
        )
    review = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"abnormal": "true"}
    ).json()["data"]
    review_item = next(row for row in review["items"] if row["id"] == order["id"])
    assert review_item["billing_status"] == "REVIEW_REQUIRED"
    assert review_item["billing_review_reason"] == "IMPLAUSIBLE_SPEED"
    # 分页
    paged = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"page_size": 1, "page": 1}
    ).json()["data"]
    assert len(paged["items"]) == 1 and paged["page_size"] == 1
    # 权限
    assert client.get(API + "/admin/orders", headers=actors["PASSENGER"]).status_code == 403
    assert client.get(API + "/admin/orders").status_code == 401


def test_admin_report_orders_payments_settlements_and_daily(actors, clock, channel, frozen):
    params = report_range()
    r = client.get(API + "/admin/reports", headers=actors["ADMIN"], params=params)
    assert r.status_code == 200, r.text
    before = r.json()["data"]
    assert before["timezone"] == "Asia/Shanghai" and before["definitions"]
    assert before["orders"]["total"] == 1
    assert before["orders"]["immediate"] == 1 and before["orders"]["reservation"] == 0
    assert before["orders"]["completed"] == 0 and before["orders"]["cancelled"] == 0
    assert before["orders"]["abnormal_observation"] == 0
    status_counts = {row["status"]: row["count"] for row in before["orders"]["by_status"]}
    assert status_counts["WAIT_PAYMENT"] == 1 and sum(status_counts.values()) == 1
    assert before["payments"] == {"succeeded_count": 0, "succeeded_total": "0.00"}
    assert before["settlements"]["income_total"] == "0.00"
    assert before["settlements"]["net_income"] == "0.00"
    assert sum(p["orders_created"] for p in before["daily"]) == 1
    assert sum(p["payments_succeeded"] for p in before["daily"]) == 0
    # 支付成功：成功收款与司机收入各一笔，订单完成
    paid = d05.pay(actors, frozen)
    assert paid.status_code == 201, paid.text
    payment = paid.json()["data"]
    assert payment["status"] == "SUCCEEDED"
    order_row = client.get(
        API + "/admin/orders", headers=actors["ADMIN"], params={"order_id": frozen["id"]}
    ).json()["data"]["items"][0]
    assert order_row["payment_id"] == payment["id"]
    assert order_row["payment_status"] == "SUCCEEDED"
    data = client.get(API + "/admin/reports", headers=actors["ADMIN"], params=params).json()["data"]
    assert data["orders"]["completed"] == 1
    assert data["payments"] == {
        "succeeded_count": 1,
        "succeeded_total": payment["amount"],
    }
    assert data["settlements"]["income_total"] == payment["amount"]
    assert data["settlements"]["income_count"] == 1
    assert data["settlements"]["refund_total"] == "0.00"
    assert data["settlements"]["net_income"] == payment["amount"]
    assert sum(p["payments_succeeded"] for p in data["daily"]) == 1
    assert sum(Decimal(p["collected_total"]) for p in data["daily"]) == Decimal(payment["amount"])
    # 合成一笔退款冲正流水（D08 未合入）：冲正与净额随之变化
    with SessionLocal.begin() as db:
        entry = db.scalar(select(SettlementEntry).filter_by(entry_type="INCOME"))
        db.add(
            SettlementEntry(
                order_id=entry.order_id,
                driver_id=entry.driver_id,
                entry_type="REFUND",
                reference_id=900002,
                amount=Decimal("-3.00"),
                occurred_at=entry.occurred_at,
            )
        )
    data = client.get(API + "/admin/reports", headers=actors["ADMIN"], params=params).json()["data"]
    net = Decimal(payment["amount"]) - Decimal("3.00")
    assert data["settlements"]["refund_total"] == "3.00"
    assert data["settlements"]["refund_count"] == 1
    assert data["settlements"]["net_income"] == f"{net:.2f}"
    # 车型过滤：命中车型保留统计，其它车型清零
    demo_types = client.get(
        API + "/admin/vehicle-types", headers=actors["ADMIN"], params={"page_size": 100}
    ).json()["data"]["items"]
    demo_id = next(row["id"] for row in demo_types if row["code"] == "DEMO")
    hit = client.get(
        API + "/admin/reports",
        headers=actors["ADMIN"],
        params={**params, "vehicle_type_id": demo_id},
    ).json()["data"]
    assert hit["vehicle_type_id"] == demo_id
    assert hit["orders"]["total"] == 1 and hit["payments"]["succeeded_count"] == 1
    with SessionLocal.begin() as db:
        other = VehicleType(code="RPT-OTHER", name="报表空车型")
        db.add(other)
        db.flush()
        other_id = str(other.id)
    try:
        empty = client.get(
            API + "/admin/reports",
            headers=actors["ADMIN"],
            params={**params, "vehicle_type_id": other_id},
        ).json()["data"]
        assert empty["orders"]["total"] == 0
        assert empty["payments"]["succeeded_count"] == 0
        assert empty["settlements"]["income_total"] == "0.00"
        assert sum(p["orders_created"] for p in empty["daily"]) == 0
    finally:
        with SessionLocal.begin() as db:
            db.execute(delete(VehicleType).where(VehicleType.code == "RPT-OTHER"))
    # 区间与权限
    now = datetime.now(UTC)
    same = client.get(
        API + "/admin/reports",
        headers=actors["ADMIN"],
        params={"from": now.isoformat(), "to": now.isoformat()},
    )
    assert same.status_code == 422 and same.json()["error"]["code"] == "INVALID_ARGUMENT"
    long = client.get(
        API + "/admin/reports",
        headers=actors["ADMIN"],
        params={"from": "2020-01-01T00:00:00+08:00", "to": "2027-01-01T00:00:00+08:00"},
    )
    assert long.status_code == 422
    assert (
        client.get(
            API + "/admin/reports",
            headers=actors["ADMIN"],
            params={**params, "vehicle_type_id": "987654321"},
        ).status_code
        == 422
    )
    assert client.get(API + "/admin/reports", headers=actors["ADMIN"]).status_code == 422
    assert (
        client.get(API + "/admin/reports", headers=actors["PASSENGER"], params=params).status_code == 403
    )
