"""D08 MySQL 8.4 concurrent claims, balance reservations, reversal and termination."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
import sqlalchemy as sa
import test_d03_concurrency as d03
import test_d04_billing as d04
import test_d05_settlement as d05

from app.core.http import BusinessError
from app.integrations.payment.adapter import Scenario
from app.integrations.payment.adapter import TestPaymentAdapter as Adapter
from app.modules.admin import tickets
from app.modules.admin.models import AuditEvent, ServiceTicket, TicketEvent
from app.modules.admin.schemas import ResolveTicketRequest
from app.modules.auth.models import AuthSession, UserAccount
from app.modules.driver.models import DriverProfile
from app.modules.order import refund, termination
from app.modules.order.models import (
    OrderStatusLog,
    OutboxEvent,
    RefundRecord,
    RequestDedup,
    RideOrder,
    SettlementEntry,
)
from app.modules.order.ports import Actor
from app.modules.order.schemas import RefundRequest


@pytest.fixture
def admin(environment):
    factory, _ = environment
    with factory.begin() as db:
        account = db.scalar(sa.select(UserAccount).filter_by(role="ADMIN"))
        session = AuthSession(
            account_id=account.id,
            session_version=account.session_version,
            token_digest=uuid4().hex.ljust(64, "0"),
            expires_at=datetime.now(UTC).replace(tzinfo=None) + timedelta(hours=1),
        )
        db.add(session)
        db.flush()
        ids = account.id, session.id
    yield ids
    with factory.begin() as db:
        db.execute(sa.delete(RefundRecord))
        db.execute(sa.delete(TicketEvent))
        db.execute(sa.delete(ServiceTicket))
        db.execute(sa.delete(AuditEvent).where(AuditEvent.object_type.in_(("REFUND", "SERVICE_TICKET"))))
        db.execute(
            sa.delete(RequestDedup).where(
                RequestDedup.action.in_(("refund.initiate", "ticket.terminate"))
            )
        )
        db.execute(sa.delete(AuthSession).where(AuthSession.id == ids[1]))


def approval(environment, admin, order, *, resolved=True):
    factory, ids = environment
    with factory.begin() as db:
        row = ServiceTicket(
            order_id=int(order.id),
            creator_id=ids["PASSENGER"][16][0],
            ticket_type="COMPLAINT" if resolved else "TERMINATE",
            content="D08 test evidence",
            status="RESOLVED" if resolved else "OPEN",
            valid_complaint=True if resolved else None,
            handler_id=admin[0] if resolved else None,
            result="批准退款" if resolved else None,
        )
        db.add(row)
        db.flush()
        return row.id


def paid(environment, monkeypatch, port):
    order = d05.frozen(environment, monkeypatch, 16)
    payment = d05.pay(environment, order, 16, port)()
    assert payment.status == "SUCCEEDED"
    return order, payment


def initiate(environment, admin, payment, ticket_id, port, *, amount="3.00", key=None):
    factory, _ = environment

    def invoke():
        with factory() as db:
            return refund.initiate(
                db,
                d03.principal(db, admin),
                RefundRequest(
                    payment_id=payment.id, ticket_id=str(ticket_id), amount=amount, reason="D08 test"
                ),
                key or uuid4().hex,
                port,
            )

    return invoke


def reversal_count(environment, order):
    factory, _ = environment
    with factory() as db:
        return db.scalar(
            sa.select(sa.func.count(SettlementEntry.id)).filter_by(
                order_id=int(order.id), entry_type="REFUND"
            )
        )


def test_fifty_same_key_single_refund_and_reversal(environment, admin, tmp_path, monkeypatch):
    port = Adapter(tmp_path / "same.db")
    order, payment = paid(environment, monkeypatch, port)
    ticket_id = approval(environment, admin, order)
    results = d03.run_race([initiate(environment, admin, payment, ticket_id, port, key="D08.same")] * 50)
    assert all(not isinstance(result, BusinessError) for result in results)
    assert all(result == results[0] and result.status == "CONFIRMED" for result in results)
    assert reversal_count(environment, order) == 1
    factory, _ = environment
    with factory() as db:
        assert db.scalar(sa.select(sa.func.count(RefundRecord.id))) == 1


def test_fifty_different_keys_same_ticket_share_durable_refund(
    environment, admin, tmp_path, monkeypatch
):
    port = Adapter(tmp_path / "different.db", refund=Scenario.UNKNOWN)
    order, payment = paid(environment, monkeypatch, port)
    ticket_id = approval(environment, admin, order)
    results = d03.run_race([initiate(environment, admin, payment, ticket_id, port) for _ in range(50)])
    assert all(not isinstance(result, BusinessError) for result in results)
    assert len({result.id for result in results}) == 1
    assert reversal_count(environment, order) == 0
    factory, _ = environment
    with factory() as db:
        row = db.get(RefundRecord, int(results[0].id))
        key = row.request_key
    port.settle_refund(key, succeeded=True)

    def reconcile():
        with factory() as db:
            return refund.reconcile(db, int(results[0].id), port)

    recovered = d03.run_race([reconcile] * 50)
    assert all(
        not isinstance(result, BusinessError) and result.status == "CONFIRMED" for result in recovered
    )
    assert reversal_count(environment, order) == 1
    with factory() as db:
        assert (
            db.scalar(
                sa.select(sa.func.count(OutboxEvent.id)).filter_by(
                    event_key=f"refund:{results[0].id}:CONFIRMED"
                )
            )
            == 1
        )


def test_two_approved_tickets_cannot_overreserve_payment(environment, admin, tmp_path, monkeypatch):
    port = Adapter(tmp_path / "balance.db", refund=Scenario.UNKNOWN)
    order, payment = paid(environment, monkeypatch, port)
    ids = [approval(environment, admin, order) for _ in range(2)]
    results = d03.run_race(
        [initiate(environment, admin, payment, ticket_id, port, amount="6.00") for ticket_id in ids]
    )
    assert sum(not isinstance(result, BusinessError) for result in results) == 1
    assert any(
        isinstance(result, BusinessError) and result.code == "REFUND_LIMIT_EXCEEDED"
        for result in results
    )
    factory, _ = environment
    with factory() as db:
        assert db.scalar(sa.select(sa.func.sum(RefundRecord.amount))) == Decimal("6.00")
    assert reversal_count(environment, order) == 0


def test_channel_confirmed_local_rollback_concurrent_recovery(environment, admin, tmp_path, monkeypatch):
    port = Adapter(tmp_path / "rollback.db")
    order, payment = paid(environment, monkeypatch, port)
    ticket_id = approval(environment, admin, order)
    original = refund.apply_result

    def fail(*args, **kwargs):
        raise RuntimeError("simulated crash after channel success")

    monkeypatch.setattr(refund, "apply_result", fail)
    with pytest.raises(RuntimeError):
        initiate(environment, admin, payment, ticket_id, port, key="D08.rollback")()
    assert reversal_count(environment, order) == 0
    monkeypatch.setattr(refund, "apply_result", original)
    results = d03.run_race(
        [initiate(environment, admin, payment, ticket_id, port, key="D08.rollback")] * 20
    )
    assert all(
        not isinstance(result, BusinessError) and result.status == "CONFIRMED" for result in results
    )
    assert reversal_count(environment, order) == 1


def terminate(environment, admin, ticket_id, *, key=None):
    factory, _ = environment

    def invoke():
        with factory() as db:
            return tickets.resolve(
                db,
                Actor(account_id=str(admin[0]), role="ADMIN"),
                str(ticket_id),
                ResolveTicketRequest(expected_status="OPEN", decision="RESOLVED", reason="批准终止"),
                key or uuid4().hex,
            )

    return invoke


def test_fifty_termination_replays_one_bill_ticket_and_release(environment, admin, monkeypatch):
    order, clock = d04.running(environment, monkeypatch, 17)
    monkeypatch.setattr(termination, "utcnow", lambda: clock[0])
    d04.record(environment, order, clock, 0, "0")()
    clock[0] += timedelta(seconds=15)
    d04.record(environment, order, clock, 1, "100")()
    ticket_id = approval(environment, admin, order, resolved=False)
    results = d03.run_race([terminate(environment, admin, ticket_id, key="D08.terminate.same")] * 50)
    assert all(not isinstance(result, BusinessError) for result in results)
    assert all(result == results[0] and result.status == "RESOLVED" for result in results)
    factory, ids = environment
    with factory() as db:
        row = db.get(RideOrder, int(order.id))
        assert row.status == "WAIT_PAYMENT" and row.version == 5 and row.actual_fare == Decimal("8.00")
        assert (
            db.scalar(sa.select(DriverProfile).filter_by(account_id=ids["DRIVER"][0][0])).busy_order_id
            is None
        )
        assert (
            db.scalar(
                sa.select(sa.func.count(TicketEvent.id)).filter_by(
                    ticket_id=ticket_id, event_type="RESOLVED"
                )
            )
            == 1
        )


def test_normal_end_races_approved_termination_only_one_bill(environment, admin, monkeypatch):
    order, clock = d04.running(environment, monkeypatch, 18)
    monkeypatch.setattr(termination, "utcnow", lambda: clock[0])
    d04.record(environment, order, clock, 0, "0")()
    clock[0] += timedelta(seconds=15)
    d04.record(environment, order, clock, 1, "100")()
    ticket_id = approval(environment, admin, order, resolved=False)
    results = d03.run_race([terminate(environment, admin, ticket_id), d04.finish(environment, order)])
    assert sum(not isinstance(result, BusinessError) for result in results) == 1
    factory, _ = environment
    with factory() as db:
        row = db.get(RideOrder, int(order.id))
        assert row.status == "WAIT_PAYMENT" and row.version == 5
        assert row.actual_distance_m == Decimal(100)
        assert db.scalar(sa.select(sa.func.count(OrderStatusLog.id)).filter_by(order_id=row.id)) == 5


def test_two_termination_tickets_one_approved_transition(environment, admin, monkeypatch):
    order, clock = d04.running(environment, monkeypatch, 19)
    monkeypatch.setattr(termination, "utcnow", lambda: clock[0])
    d04.record(environment, order, clock, 0, "0")()
    clock[0] += timedelta(seconds=15)
    d04.record(environment, order, clock, 1, "100")()
    ticket_ids = [approval(environment, admin, order, resolved=False) for _ in range(2)]
    results = d03.run_race([terminate(environment, admin, identity) for identity in ticket_ids])
    assert sum(not isinstance(result, BusinessError) for result in results) == 1
    factory, _ = environment
    with factory() as db:
        assert (
            db.scalar(
                sa.select(sa.func.count(ServiceTicket.id)).where(
                    ServiceTicket.id.in_(ticket_ids), ServiceTicket.status == "RESOLVED"
                )
            )
            == 1
        )
