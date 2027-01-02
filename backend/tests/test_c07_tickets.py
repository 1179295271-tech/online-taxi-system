"""C07 服务工单：司乘提交/证据/查询，管理员受理、追加与处置（审计 + 受控证据）。"""

from io import BytesIO

import pytest
import test_d03_orders as d03
import test_d04_trip as d04
from PIL import Image
from sqlalchemy import delete, select

from app.core.config import settings
from app.db.session import SessionLocal
from app.modules.admin.models import AuditEvent, ServiceTicket, TicketEvent
from app.modules.auth.models import PrivateFile, UserAccount

actors = d03.actors
clock = d04.clock
client = d03.client
API = d03.API


@pytest.fixture(autouse=True)
def storage(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "private_file_root", tmp_path)


@pytest.fixture
def cleanup():
    files: list[int] = []
    yield files
    with SessionLocal.begin() as db:
        db.execute(delete(TicketEvent))
        db.execute(delete(ServiceTicket))
        db.execute(delete(AuditEvent).where(AuditEvent.object_type == "SERVICE_TICKET"))
        if files:
            db.execute(delete(PrivateFile).where(PrivateFile.id.in_(files)))


def picture():
    image = BytesIO()
    Image.new("RGB", (8, 8)).save(image, format="PNG")
    return image.getvalue()


def upload(actor, cleanup, purpose="EVIDENCE"):
    r = client.post(
        API + "/files",
        headers=actor,
        data={"purpose": purpose},
        files={"file": ("image", picture(), "application/octet-stream")},
    )
    assert r.status_code == 200, r.text
    file_id = r.json()["data"]["file_id"]
    cleanup.append(int(file_id))
    return file_id


def create_ticket(actor, body):
    return client.post(API + "/tickets", headers=actor, json=body)


def admin_id():
    with SessionLocal() as db:
        return str(db.scalar(select(UserAccount.id).filter_by(role="ADMIN")))


def test_refund_application_is_owned_paid_order_and_keeps_payment_unchanged(actors, cleanup):
    from datetime import UTC, datetime

    from app.modules.order.models import RideOrder

    order = d03.create(actors).json()["data"]
    body = {"order_id": order["id"], "ticket_type": "REFUND", "content": "申请退还多收车费"}
    assert create_ticket(actors["OTHER"], body).status_code == 404
    assert create_ticket(actors["PASSENGER"], body).status_code == 422
    with SessionLocal.begin() as db:
        row = db.get(RideOrder, int(order["id"]))
        row.status, row.paid_at = "COMPLETED", datetime.now(UTC).replace(tzinfo=None)
    response = create_ticket(actors["PASSENGER"], body)
    assert response.status_code == 201, response.text
    assert response.json()["data"]["ticket_type"] == "REFUND"
    assert response.json()["data"]["status"] == "OPEN"
    assert create_ticket(actors["PASSENGER"], body).status_code == 409
    with SessionLocal() as db:
        row = db.get(RideOrder, int(order["id"]))
        assert row.status == "COMPLETED" and row.paid_at


def test_passenger_ticket_create_evidence_and_own_visibility(actors, cleanup):
    order = d03.create(actors).json()["data"]
    first = upload(actors["PASSENGER"], cleanup)
    second = upload(actors["PASSENGER"], cleanup)
    other_file = upload(actors["OTHER"], cleanup)
    identity_file = upload(actors["PASSENGER"], cleanup, "IDENTITY")
    body = {
        "order_id": order["id"],
        "ticket_type": "COMPLAINT",
        "content": "司机绕路，要求核实",
        "evidence_file_ids": [first, second],
    }
    r = create_ticket(actors["PASSENGER"], body)
    assert r.status_code == 201, r.text
    ticket = r.json()["data"]
    assert ticket["status"] == "OPEN" and ticket["ticket_type"] == "COMPLAINT"
    assert ticket["content"] == "司机绕路，要求核实"
    assert ticket["result"] is None and ticket["handler_id"] is None
    assert ticket["evidence_file_ids"] == [first, second]
    assert [(e["event_type"], e["file_id"], e["content"]) for e in ticket["events"]] == [
        ("CREATED", first, "司机绕路，要求核实"),
        ("EVIDENCE", second, "提交证据材料"),
    ]
    # 证据必须为本人 EVIDENCE 文件
    for bad in ([other_file], [identity_file], ["99999999"]):
        denied = create_ticket(actors["PASSENGER"], body | {"evidence_file_ids": bad})
        assert denied.status_code == 404, denied.text
    # 无关乘客不能建单；管理员不走司乘入口
    assert create_ticket(actors["OTHER"], body | {"evidence_file_ids": []}).status_code == 404
    assert create_ticket(actors["ADMIN"], body | {"evidence_file_ids": []}).status_code == 403
    # 契约校验
    assert create_ticket(actors["PASSENGER"], body | {"content": ""}).status_code == 422
    assert create_ticket(actors["PASSENGER"], body | {"ticket_type": "UNKNOWN"}).status_code == 422
    assert create_ticket(actors["PASSENGER"], body | {"order_id": "99999999"}).status_code == 404
    # 本人列表与详情
    listing = client.get(API + "/tickets", headers=actors["PASSENGER"]).json()["data"]
    assert [t["id"] for t in listing["items"]] == [ticket["id"]] and listing["total"] == 1
    filtered = client.get(
        API + "/tickets",
        headers=actors["PASSENGER"],
        params={"ticket_type": "COMPLAINT", "order_id": order["id"]},
    ).json()["data"]
    assert filtered["total"] == 1
    empty = client.get(
        API + "/tickets", headers=actors["PASSENGER"], params={"ticket_type": "APPEAL"}
    ).json()["data"]
    assert empty["total"] == 0
    assert client.get(API + "/tickets", headers=actors["DRIVER"]).json()["data"]["total"] == 0
    detail = client.get(API + f"/tickets/{ticket['id']}", headers=actors["PASSENGER"])
    assert detail.status_code == 200 and detail.json()["data"] == ticket
    assert client.get(API + f"/tickets/{ticket['id']}", headers=actors["ADMIN"]).status_code == 200
    assert client.get(API + f"/tickets/{ticket['id']}", headers=actors["OTHER"]).status_code == 404
    assert client.get(API + f"/tickets/{ticket['id']}", headers=actors["DRIVER"]).status_code == 404
    assert client.get(API + "/tickets/99999999", headers=actors["PASSENGER"]).status_code == 404
    assert client.get(API + "/tickets").status_code == 401


def test_trip_started_terminate_ticket_and_append_events(actors, clock, cleanup):
    order = d03.create(actors).json()["data"]
    early = create_ticket(
        actors["PASSENGER"],
        {
            "order_id": order["id"],
            "ticket_type": "TERMINATE",
            "content": "提前终止",
            "evidence_file_ids": [],
        },
    )
    assert early.status_code == 422 and early.json()["error"]["code"] == "INVALID_ARGUMENT"
    accepted = d03.command(actors, order, "accept")
    assert accepted.status_code == 200, accepted.text
    order = accepted.json()["data"]
    for action in ("arrive", "start"):
        response = d04.step(actors, order, action)
        assert response.status_code == 200, response.text
        order = response.json()["data"]
    assert order["status"] == "IN_TRIP"
    file_id = upload(actors["DRIVER"], cleanup)
    r = create_ticket(
        actors["DRIVER"],
        {
            "order_id": order["id"],
            "ticket_type": "TERMINATE",
            "content": "车辆故障，申请终止行程",
            "evidence_file_ids": [file_id],
        },
    )
    assert r.status_code == 201, r.text
    ticket = r.json()["data"]
    assert ticket["status"] == "OPEN" and ticket["ticket_type"] == "TERMINATE"
    assert client.get(API + f"/tickets/{ticket['id']}", headers=actors["PASSENGER"]).status_code == 200
    assert client.get(API + f"/tickets/{ticket['id']}", headers=actors["OTHER"]).status_code == 404
    extra = upload(actors["DRIVER"], cleanup)
    e1 = client.post(
        API + f"/tickets/{ticket['id']}/events",
        headers=actors["DRIVER"],
        json={"event_type": "EVIDENCE", "content": "现场照片", "file_id": extra},
    )
    assert e1.status_code == 201, e1.text
    assert e1.json()["data"]["event_type"] == "EVIDENCE" and e1.json()["data"]["file_id"] == extra
    e2 = client.post(
        API + f"/tickets/{ticket['id']}/events",
        headers=actors["PASSENGER"],
        json={"event_type": "COMMENT", "content": "同意终止"},
    )
    assert e2.status_code == 201 and e2.json()["data"]["file_id"] is None
    # 追加接口不能伪造 CREATED / RESOLVED
    for forged in ("CREATED", "RESOLVED"):
        forged_response = client.post(
            API + f"/tickets/{ticket['id']}/events",
            headers=actors["DRIVER"],
            json={"event_type": forged, "content": "x"},
        )
        assert forged_response.status_code == 422
    # 他人的证据文件不能挂到本人工单；无关乘客不能追加
    stolen = client.post(
        API + f"/tickets/{ticket['id']}/events",
        headers=actors["DRIVER"],
        json={
            "event_type": "EVIDENCE",
            "content": "x",
            "file_id": upload(actors["PASSENGER"], cleanup),
        },
    )
    assert stolen.status_code == 404
    assert (
        client.post(
            API + f"/tickets/{ticket['id']}/events",
            headers=actors["OTHER"],
            json={"event_type": "COMMENT", "content": "x"},
        ).status_code
        == 404
    )
    detail = client.get(API + f"/tickets/{ticket['id']}", headers=actors["DRIVER"]).json()["data"]
    assert [e["event_type"] for e in detail["events"]] == ["CREATED", "EVIDENCE", "COMMENT"]
    assert detail["evidence_file_ids"] == [file_id, extra]


def test_admin_claim_resolve_audit_and_controlled_evidence(actors, clock, cleanup, monkeypatch):
    from app.modules.order import termination

    monkeypatch.setattr(termination, "utcnow", lambda: clock[0])
    order = d04.started(actors)
    evidence = upload(actors["PASSENGER"], cleanup)
    created = create_ticket(
        actors["PASSENGER"],
        {
            "order_id": order["id"],
            "ticket_type": "COMPLAINT",
            "content": "司机绕路，要求核实",
            "evidence_file_ids": [evidence],
        },
    )
    ticket = created.json()["data"]
    # 未受理前管理员不能读取受控证据，但可查看工单
    assert client.get(API + f"/files/{evidence}", headers=actors["ADMIN"]).status_code == 404
    assert client.get(API + f"/tickets/{ticket['id']}", headers=actors["ADMIN"]).status_code == 200
    listing = client.get(
        API + "/admin/tickets",
        headers=actors["ADMIN"],
        params={"status": "OPEN", "ticket_type": "COMPLAINT", "order_id": order["id"]},
    ).json()["data"]
    assert ticket["id"] in [t["id"] for t in listing["items"]]
    assert client.get(API + "/admin/tickets", headers=actors["PASSENGER"]).status_code == 403
    # 管理员首次追加即受理：PROCESSING + handler_id，此后可读取受控证据
    claim = client.post(
        API + f"/tickets/{ticket['id']}/events",
        headers=actors["ADMIN"],
        json={"event_type": "COMMENT", "content": "已受理，核实中"},
    )
    assert claim.status_code == 201, claim.text
    admin = admin_id()
    detail = client.get(API + f"/tickets/{ticket['id']}", headers=actors["ADMIN"]).json()["data"]
    assert detail["status"] == "PROCESSING" and detail["handler_id"] == admin
    assert client.get(API + f"/files/{evidence}", headers=actors["ADMIN"]).status_code == 200
    assert client.get(API + f"/files/{evidence}", headers=actors["OTHER"]).status_code == 404
    # 处置：expected_status 必须匹配
    wrong = client.post(
        API + f"/admin/tickets/{ticket['id']}/resolve",
        headers=actors["ADMIN"],
        json={"decision": "RESOLVED", "reason": "核实绕路属实", "expected_status": "OPEN"},
    )
    assert wrong.status_code == 409 and wrong.json()["error"]["code"] == "STATE_CONFLICT"
    resolved = client.post(
        API + f"/admin/tickets/{ticket['id']}/resolve",
        headers=actors["ADMIN"],
        json={
            "decision": "RESOLVED",
            "reason": "核实绕路属实，按规则处理",
            "expected_status": "PROCESSING",
        },
    )
    assert resolved.status_code == 200, resolved.text
    done = resolved.json()["data"]
    assert done["status"] == "RESOLVED" and done["result"] == "核实绕路属实，按规则处理"
    assert done["handler_id"] == admin
    assert [e["event_type"] for e in done["events"]] == ["CREATED", "COMMENT", "RESOLVED"]
    assert done["events"][-1]["actor_id"] == admin and done["events"][-1]["file_id"] is None
    # 已结单不能再处置或追加
    again = client.post(
        API + f"/admin/tickets/{ticket['id']}/resolve",
        headers=actors["ADMIN"],
        json={"decision": "REJECTED", "reason": "重复", "expected_status": "PROCESSING"},
    )
    assert again.status_code == 409
    assert (
        client.post(
            API + f"/tickets/{ticket['id']}/events",
            headers=actors["PASSENGER"],
            json={"event_type": "COMMENT", "content": "补充"},
        ).status_code
        == 409
    )
    with SessionLocal() as db:
        row = db.get(ServiceTicket, int(ticket["id"]))
        assert row.valid_complaint is True and row.handler_id == int(admin)
        audit = db.scalar(
            select(AuditEvent).filter_by(object_type="SERVICE_TICKET", object_id=ticket["id"])
        )
        assert audit.action == "RESOLVE" and audit.reason == "核实绕路属实，按规则处理"
        assert audit.change_json["after"]["decision"] == "RESOLVED"
    # 驳回（REJECTED）同样结单，审计区分；有效投诉标记为否
    second = create_ticket(
        actors["DRIVER"],
        {"order_id": order["id"], "ticket_type": "APPEAL", "content": "对判责申诉"},
    ).json()["data"]
    rejected = client.post(
        API + f"/admin/tickets/{second['id']}/resolve",
        headers=actors["ADMIN"],
        json={"decision": "REJECTED", "reason": "证据不足，不予支持", "expected_status": "OPEN"},
    )
    assert rejected.status_code == 200, rejected.text
    closed = rejected.json()["data"]
    assert closed["status"] == "RESOLVED" and closed["result"] == "证据不足，不予支持"
    assert closed["handler_id"] == admin
    with SessionLocal() as db:
        assert db.get(ServiceTicket, int(second["id"])).valid_complaint is False
        audit = db.scalar(
            select(AuditEvent).filter_by(object_type="SERVICE_TICKET", object_id=second["id"])
        )
        assert audit.action == "REJECT"
    # 无实际观测时异常终止转核查，工单保持待处理；驳回可结单
    term = create_ticket(
        actors["DRIVER"],
        {"order_id": order["id"], "ticket_type": "TERMINATE", "content": "车辆故障"},
    ).json()["data"]
    blocked = client.post(
        API + f"/admin/tickets/{term['id']}/resolve",
        headers=actors["ADMIN"],
        json={"decision": "RESOLVED", "reason": "同意终止", "expected_status": "OPEN"},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "BILLING_REVIEW_REQUIRED"
    assert (
        client.get(API + f"/tickets/{term['id']}", headers=actors["ADMIN"]).json()["data"]["status"]
        == "OPEN"
    )
    closed = client.post(
        API + f"/admin/tickets/{term['id']}/resolve",
        headers=actors["ADMIN"],
        json={"decision": "REJECTED", "reason": "继续完成行程", "expected_status": "OPEN"},
    )
    assert closed.status_code == 200 and closed.json()["data"]["status"] == "RESOLVED"
    # 非管理员不能调用管理接口
    assert (
        client.post(
            API + f"/admin/tickets/{term['id']}/resolve",
            headers=actors["DRIVER"],
            json={"decision": "REJECTED", "reason": "x", "expected_status": "OPEN"},
        ).status_code
        == 403
    )


def test_lost_item_visible_to_assigned_driver_only_after_completed(actors, cleanup):
    from app.modules.order.models import RideOrder

    order = d03.create(actors).json()["data"]
    body = {"order_id": order["id"], "ticket_type": "LOST_ITEM", "content": "后排蓝色折伞"}
    assert create_ticket(actors["PASSENGER"], body).status_code == 422
    d03.command(actors, order, "accept").raise_for_status()
    with SessionLocal.begin() as db:
        db.get(RideOrder, int(order["id"])).status = "COMPLETED"
    created = create_ticket(actors["PASSENGER"], body)
    assert created.status_code == 201
    ticket = created.json()["data"]["id"]

    def items(role):
        return client.get(
            API + "/tickets", params={"ticket_type": "LOST_ITEM"}, headers=actors[role]
        ).json()["data"]["items"]

    assert [row["id"] for row in items("DRIVER")] == [ticket]
    assert items("OTHER") == []
    event = client.post(
        API + f"/tickets/{ticket}/events",
        headers=actors["DRIVER"],
        json={"event_type": "COMMENT", "content": "已在后排找到"},
    )
    assert event.status_code < 300
    assert (
        client.get(API + f"/tickets/{ticket}", headers=actors["PASSENGER"]).json()["data"]["events"][-1][
            "content"
        ]
        == "已在后排找到"
    )
