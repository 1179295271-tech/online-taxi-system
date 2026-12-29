import hashlib
import hmac
import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from app.core.config import settings
from app.core.http import BusinessError
from app.integrations.payment.adapter import Scenario, get_payment_port
from app.integrations.payment.adapter import TestPaymentAdapter as Adapter
from app.modules.order.ports import PaymentInitiation, RefundStatus, TrustedRefundResult
from app.modules.order.schemas import PaymentStatus


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    path = tmp_path / "provider.db"
    monkeypatch.setattr(settings, "test_payment_db", path)
    return path


def pays(port, key="pay.1", amount="27.60", order="R001"):
    return port.initiate(order, amount, key, "TEST").result


def rejected(code, fn, *args, **kwargs):
    with pytest.raises(BusinessError) as exc:
        fn(*args, **kwargs)
    assert exc.value.code == code


@pytest.mark.parametrize(
    "amount",
    ["0.00", "1", "1.2", "1.001", "-1.00", "+1.00", "01.00", "NaN", "1e2", "100000000.00", 1.0, None],
)
def test_invalid_channel_amount(ledger, amount):
    port = get_payment_port()
    rejected("INVALID_AMOUNT", pays, port, amount=amount)
    original = pays(port).provider_trade_no
    rejected("INVALID_AMOUNT", port.refund, original, amount, "refund.1")


@pytest.mark.parametrize("key", ["", " x", "a/b", "x" * 101, None])
def test_invalid_keys(ledger, key):
    port = get_payment_port()
    rejected("INVALID_ARGUMENT", pays, port, key=key)
    rejected("INVALID_ARGUMENT", port.query, key, None)
    rejected("INVALID_ARGUMENT", port.query_refund, key)


def test_channel_order_and_reference_validation(ledger):
    port = get_payment_port()
    rejected("UNSUPPORTED_CHANNEL", port.initiate, "R1", "1.00", "k", "REAL")
    for order in ("", " ", "x" * 33):
        rejected("INVALID_ARGUMENT", pays, port, order=order)
    first = pays(port, amount="99999999.99")
    second = pays(port, "pay.2", "0.01", "R002")
    assert first.provider_trade_no != second.provider_trade_no
    rejected("IDEMPOTENCY_CONFLICT", pays, port, amount="1.00")
    rejected("IDEMPOTENCY_CONFLICT", pays, port, amount="99999999.99", order="different")
    rejected("RESOURCE_NOT_FOUND", port.query, "pay.1", second.provider_trade_no)
    rejected("RESOURCE_NOT_FOUND", port.query, "missing", None)
    rejected("RESOURCE_NOT_FOUND", port.query_refund, "missing")
    rejected("RESOURCE_NOT_FOUND", port.refund, "unknown", "0.01", "refund")
    assert port.query("pay.1", first.provider_trade_no) == first


@pytest.mark.parametrize(
    "scenario,status",
    [
        (Scenario.SUCCESS, PaymentStatus.SUCCEEDED),
        (Scenario.FAILURE, PaymentStatus.FAILED),
        (Scenario.PENDING, PaymentStatus.PROCESSING),
        (Scenario.UNKNOWN, PaymentStatus.UNKNOWN),
    ],
)
def test_payment_lifecycle(ledger, scenario, status):
    port = Adapter(ledger, payment=scenario)
    initiation = port.initiate("R001", "27.60", "pay.1", "TEST")
    assert isinstance(initiation, PaymentInitiation) and initiation.payment_parameters is None
    original = initiation.result
    assert original.provider == "TEST" and original.status == status
    assert original.occurred_at.utcoffset().total_seconds() == 0
    assert pays(get_payment_port()) == original
    if status != PaymentStatus.SUCCEEDED:
        rejected("STATE_CONFLICT", port.refund, original.provider_trade_no, "0.01", "r")
    if status in (PaymentStatus.UNKNOWN, PaymentStatus.PROCESSING):
        final = port.settle_payment("pay.1", succeeded=True)
        assert (
            final.provider_trade_no == original.provider_trade_no
            and final.status == PaymentStatus.SUCCEEDED
        )
        assert port.settle_payment("pay.1", succeeded=True) == final
        assert get_payment_port().query("pay.1", None) == final
    rejected("STATE_CONFLICT", port.settle_payment, "pay.1", succeeded=(status == PaymentStatus.FAILED))


def test_timeout_recovery_for_payment_and_refund(ledger):
    port = Adapter(ledger, payment=Scenario.TIMEOUT, refund=Scenario.TIMEOUT)
    with pytest.raises(TimeoutError):
        pays(port)
    recovered = get_payment_port().query("pay.1", None)
    assert pays(port) == recovered and recovered.status == PaymentStatus.SUCCEEDED
    with pytest.raises(TimeoutError):
        port.refund(recovered.provider_trade_no, "27.60", "r")
    refund = get_payment_port().query_refund("r")
    assert refund.status == RefundStatus.CONFIRMED
    assert port.refund(recovered.provider_trade_no, "27.60", "r") == refund
    rejected("REFUND_LIMIT_EXCEEDED", port.refund, recovered.provider_trade_no, "0.01", "r2")


@pytest.mark.parametrize(
    "scenario,status",
    [
        (Scenario.SUCCESS, RefundStatus.CONFIRMED),
        (Scenario.FAILURE, RefundStatus.FAILED),
        (Scenario.PENDING, RefundStatus.PENDING),
        (Scenario.UNKNOWN, RefundStatus.UNKNOWN),
    ],
)
def test_refund_lifecycle_and_reserved_balance(ledger, scenario, status):
    port = Adapter(ledger, refund=scenario)
    trade = pays(port).provider_trade_no
    first = port.refund(trade, "20.00", "refund.1")
    assert (
        isinstance(first, TrustedRefundResult)
        and first.original_trade_no == trade
        and first.status == status
    )
    assert get_payment_port().refund(trade, "20.00", "refund.1") == first
    rejected("IDEMPOTENCY_CONFLICT", port.refund, trade, "20.01", "refund.1")
    other = pays(port, "pay.2", order="R002").provider_trade_no
    rejected("IDEMPOTENCY_CONFLICT", port.refund, other, "20.00", "refund.1")
    if status != RefundStatus.FAILED:
        rejected("REFUND_LIMIT_EXCEEDED", port.refund, trade, "7.61", "oversized")
    if status in (RefundStatus.PENDING, RefundStatus.UNKNOWN):
        assert port.settle_refund("refund.1", succeeded=False).status == RefundStatus.FAILED
        rejected("STATE_CONFLICT", port.settle_refund, "refund.1", succeeded=True)
    remaining = "7.60" if status == RefundStatus.CONFIRMED else "27.60"
    assert get_payment_port().refund(trade, remaining, "refund.2").status == RefundStatus.CONFIRMED
    rejected("REFUND_LIMIT_EXCEEDED", port.refund, trade, "0.01", "refund.3")


def test_notification_is_verified_and_reconciled(ledger):
    port = Adapter(ledger, payment=Scenario.UNKNOWN)
    first = pays(port)
    body, headers = port.make_notification("pay.1")
    assert get_payment_port().verify_notification(body, headers) == first
    final = port.settle_payment("pay.1", succeeded=True)
    assert port.verify_notification(body, {k.upper(): v for k, v in headers.items()}) == final
    assert port.verify_notification(body, headers) == final
    for supplied in (
        {},
        {"X-Test-Payment-Signature": "错误"},
        headers | {next(iter(headers)).upper(): "duplicate"},
    ):
        rejected("INVALID_PAYMENT_NOTIFICATION", port.verify_notification, body, supplied)
    rejected("INVALID_PAYMENT_NOTIFICATION", port.verify_notification, body + b" ", headers)
    other = Adapter(ledger.with_name("other-provider.db"))
    rejected("INVALID_PAYMENT_NOTIFICATION", other.verify_notification, body, headers)

    # Represent an authentic provider delivering inconsistent references or malformed data.
    with closing(sqlite3.connect(ledger)) as db:
        key = db.execute("SELECT secret FROM signing_key WHERE id=1").fetchone()[0]
    for changed, code in [
        ({"amount": "0.01"}, "PAYMENT_MISMATCH"),
        ({"order_no": "R002"}, "PAYMENT_MISMATCH"),
        ({"provider_trade_no": "other"}, "RESOURCE_NOT_FOUND"),
        ({"request_key": "absent"}, "RESOURCE_NOT_FOUND"),
        ({"status": "SUCCEEDED"}, "INVALID_ARGUMENT"),
    ]:
        raw = json.dumps(json.loads(body) | changed).encode()
        signature = hmac.new(key, raw, hashlib.sha256).hexdigest()
        rejected(code, port.verify_notification, raw, {"x-test-payment-signature": signature})


def test_simultaneous_payments_and_refunds(ledger):
    workers = 8
    ports = [Adapter(ledger) for _ in range(workers)]
    barrier = Barrier(workers)

    def payment(port):
        barrier.wait(timeout=10)
        return pays(port)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        payments = list(pool.map(payment, ports))
    assert all(p == payments[0] for p in payments)
    trade = payments[0].provider_trade_no

    def partial(port):
        barrier.wait(timeout=10)
        return port.refund(trade, "7.60", "partial")

    with ThreadPoolExecutor(max_workers=workers) as pool:
        refunds = list(pool.map(partial, ports))
    assert all(refund == refunds[0] for refund in refunds)

    def remainder(index):
        barrier.wait(timeout=10)
        try:
            return ports[index].refund(trade, "20.00", f"r.{index}").status
        except BusinessError as exc:
            return exc.code

    with ThreadPoolExecutor(max_workers=workers) as pool:
        outcomes = list(pool.map(remainder, range(workers)))
    assert outcomes.count(RefundStatus.CONFIRMED) == 1
    assert outcomes.count("REFUND_LIMIT_EXCEEDED") == workers - 1


def test_test_channel_disabled_in_production(ledger, monkeypatch):
    port = get_payment_port()
    pays(port)
    restarted = Adapter(ledger)
    body, headers = restarted.make_notification("pay.1")
    monkeypatch.setattr(settings, "app_env", "production")
    rejected("PROVIDER_UNAVAILABLE", get_payment_port)
    unused = ledger.with_name("production.db")
    rejected("PROVIDER_UNAVAILABLE", Adapter, unused)
    assert not unused.exists()
    rejected("PROVIDER_UNAVAILABLE", pays, port)
    rejected("PROVIDER_UNAVAILABLE", restarted.verify_notification, body, headers)
    rejected("PROVIDER_UNAVAILABLE", restarted.make_notification, "pay.1")


def test_late_failure_and_late_refund_confirmation(ledger):
    port = Adapter(ledger, payment=Scenario.PENDING, refund=Scenario.UNKNOWN)
    first = pays(port)
    body, headers = port.make_notification("pay.1")
    failed = port.settle_payment("pay.1", succeeded=False)
    assert port.verify_notification(body, headers) == failed
    assert failed.status == PaymentStatus.FAILED and failed.provider_trade_no == first.provider_trade_no
    successful = pays(get_payment_port(), "pay.retry")
    refund = port.refund(successful.provider_trade_no, "27.60", "refund.retry")
    confirmed = port.settle_refund("refund.retry", succeeded=True)
    assert confirmed.status == RefundStatus.CONFIRMED and confirmed.provider_ref == refund.provider_ref
    assert get_payment_port().query_refund("refund.retry") == confirmed
    rejected("STATE_CONFLICT", port.settle_refund, "refund.retry", succeeded=False)
    rejected("REFUND_LIMIT_EXCEEDED", port.refund, successful.provider_trade_no, "0.01", "extra")


def test_unavailable_channel_storage(ledger):
    ledger.write_bytes(b"unavailable test database")
    rejected("PROVIDER_UNAVAILABLE", get_payment_port)
