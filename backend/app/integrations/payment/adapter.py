"""Local test payment channel implementing the D01 PaymentPort."""

import hashlib
import hmac
import secrets
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from uuid import uuid4

from pydantic import TypeAdapter, ValidationError

from app.common.contracts import ContractModel, IdempotencyKey, Money
from app.core.config import settings
from app.core.http import BusinessError
from app.modules.order.ports import (
    PaymentInitiation,
    PaymentPort,
    RefundStatus,
    TrustedPaymentResult,
    TrustedRefundResult,
)
from app.modules.order.schemas import PaymentStatus


class Scenario(StrEnum):
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"
    PENDING = "PENDING"
    UNKNOWN = "UNKNOWN"
    TIMEOUT = "TIMEOUT"


PAYMENT_STATUS = {
    Scenario.SUCCESS: PaymentStatus.SUCCEEDED,
    Scenario.FAILURE: PaymentStatus.FAILED,
    Scenario.PENDING: PaymentStatus.PROCESSING,
    Scenario.UNKNOWN: PaymentStatus.UNKNOWN,
    Scenario.TIMEOUT: PaymentStatus.SUCCEEDED,
}
REFUND_STATUS = {
    Scenario.SUCCESS: RefundStatus.CONFIRMED,
    Scenario.FAILURE: RefundStatus.FAILED,
    Scenario.PENDING: RefundStatus.PENDING,
    Scenario.UNKNOWN: RefundStatus.UNKNOWN,
    Scenario.TIMEOUT: RefundStatus.CONFIRMED,
}

KEY = TypeAdapter(IdempotencyKey)
AMOUNT = TypeAdapter(Money)
SIGNATURE = "x-test-payment-signature"


def require_test_environment() -> None:
    if settings.app_env not in ("development", "test"):
        raise BusinessError(503, "PROVIDER_UNAVAILABLE", "生产环境未配置支付渠道")


def validate_key(key: str) -> None:
    try:
        KEY.validate_python(key)
    except ValidationError:
        raise BusinessError(422, "INVALID_ARGUMENT", "渠道请求键格式错误") from None


def cents(amount: str) -> int:
    # The business payment and refund columns both use DECIMAL(10, 2).
    if not isinstance(amount, str) or len(amount) > 11:
        raise BusinessError(422, "INVALID_AMOUNT", "金额超出渠道范围")
    try:
        AMOUNT.validate_python(amount)
    except ValidationError:
        raise BusinessError(422, "INVALID_AMOUNT", "金额须为两位小数字符串") from None
    value = int(Decimal(amount) * 100)
    if value == 0:
        raise BusinessError(422, "INVALID_AMOUNT", "渠道交易金额须大于零")
    return value


def money(value: int) -> str:
    return f"{value // 100}.{value % 100:02d}"


def now() -> str:
    return datetime.now(UTC).isoformat()


def conflict() -> BusinessError:
    return BusinessError(409, "IDEMPOTENCY_CONFLICT", "同一渠道请求键对应的交易参数不同")


def payment_result(row: sqlite3.Row) -> TrustedPaymentResult:
    return TrustedPaymentResult(
        provider="TEST",
        request_key=row["request_key"],
        order_no=row["order_no"],
        provider_trade_no=row["trade_no"],
        amount=money(row["cents"]),
        status=row["status"],
        occurred_at=row["updated_at"],
    )


def refund_result(row: sqlite3.Row) -> TrustedRefundResult:
    return TrustedRefundResult(
        provider="TEST",
        request_key=row["request_key"],
        original_trade_no=row["trade_no"],
        provider_ref=row["refund_no"],
        amount=money(row["cents"]),
        status=row["status"],
        occurred_at=row["updated_at"],
    )


class Notice(ContractModel):
    """A signed query signal. The ledger supplies the authoritative status."""

    request_key: IdempotencyKey
    provider_trade_no: str
    order_no: str
    amount: Money


class TestPaymentAdapter:
    def __init__(
        self, path: Path, *, payment: Scenario = Scenario.SUCCESS, refund: Scenario = Scenario.SUCCESS
    ):
        require_test_environment()
        self.path = path
        self.payment_scenario = Scenario(payment)
        self.refund_scenario = Scenario(refund)
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise BusinessError(503, "PROVIDER_UNAVAILABLE", "测试支付渠道存储不可用") from exc
        with self._connection(write=True) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS payment (
                request_key TEXT PRIMARY KEY, trade_no TEXT NOT NULL UNIQUE, order_no TEXT NOT NULL,
                cents INTEGER NOT NULL CHECK(cents > 0), status TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS refund (
                request_key TEXT PRIMARY KEY, refund_no TEXT NOT NULL UNIQUE,
                trade_no TEXT NOT NULL REFERENCES payment(trade_no), cents INTEGER NOT NULL CHECK(cents > 0),
                status TEXT NOT NULL, updated_at TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS refund_trade ON refund(trade_no)")
            db.execute(
                "CREATE TABLE IF NOT EXISTS signing_key (id INTEGER PRIMARY KEY CHECK(id=1), secret BLOB NOT NULL)"
            )
            db.execute("INSERT OR IGNORE INTO signing_key VALUES (1, ?)", (secrets.token_bytes(32),))

    @contextmanager
    def _connection(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        require_test_environment()
        try:
            with closing(sqlite3.connect(self.path, timeout=10)) as db:
                db.row_factory = sqlite3.Row
                db.execute("PRAGMA foreign_keys=ON")
                with db:
                    if write:
                        # Serialize the availability check and reservation, including across processes.
                        db.execute("BEGIN IMMEDIATE")
                    yield db
        except sqlite3.DatabaseError as exc:
            raise BusinessError(
                503, "PROVIDER_UNAVAILABLE", "测试支付渠道存储不可用，请按原请求键查询"
            ) from exc

    def initiate(self, order_no: str, amount: str, request_key: str, channel: str) -> PaymentInitiation:
        if channel != "TEST":
            raise BusinessError(422, "UNSUPPORTED_CHANNEL", "测试适配器仅接受 TEST 渠道")
        if not isinstance(order_no, str) or not order_no.strip() or len(order_no) > 32:
            raise BusinessError(422, "INVALID_ARGUMENT", "订单编号无效")
        validate_key(request_key)
        value = cents(amount)
        with self._connection(write=True) as db:
            row = db.execute("SELECT * FROM payment WHERE request_key=?", (request_key,)).fetchone()
            if row:
                if (row["order_no"], row["cents"]) != (order_no, value):
                    raise conflict()
                return PaymentInitiation(result=payment_result(row), payment_parameters=None)
            row = db.execute(
                "INSERT INTO payment VALUES (?, ?, ?, ?, ?, ?) RETURNING *",
                (
                    request_key,
                    "TEST-P-" + uuid4().hex,
                    order_no,
                    value,
                    PAYMENT_STATUS[self.payment_scenario],
                    now(),
                ),
            ).fetchone()
        if self.payment_scenario == Scenario.TIMEOUT:
            raise TimeoutError("支付渠道响应超时，请按原请求键查询")
        return PaymentInitiation(result=payment_result(row), payment_parameters=None)

    def query(self, request_key: str, provider_trade_no: str | None) -> TrustedPaymentResult:
        validate_key(request_key)
        with self._connection() as db:
            row = db.execute("SELECT * FROM payment WHERE request_key=?", (request_key,)).fetchone()
        if not row or (provider_trade_no is not None and row["trade_no"] != provider_trade_no):
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "渠道交易不存在")
        return payment_result(row)

    def make_notification(self, request_key: str) -> tuple[bytes, dict[str, str]]:
        """Server-side test driver only. No HTTP endpoint exposes this method."""
        payment = self.query(request_key, None)
        notice = Notice(
            request_key=request_key,
            provider_trade_no=payment.provider_trade_no,
            order_no=payment.order_no,
            amount=payment.amount,
        )
        body = notice.model_dump_json().encode()
        return body, {SIGNATURE: self._signature(body)}

    def _signature(self, body: bytes) -> str:
        with self._connection() as db:
            key = db.execute("SELECT secret FROM signing_key WHERE id=1").fetchone()[0]
        return hmac.new(key, body, hashlib.sha256).hexdigest()

    def verify_notification(self, body: bytes, headers: dict[str, str]) -> TrustedPaymentResult:
        require_test_environment()
        signatures = [v for k, v in headers.items() if k.lower() == SIGNATURE]
        if (
            not isinstance(body, bytes)
            or len(body) > 8192
            or len(signatures) != 1
            or not isinstance(signatures[0], str)
            or not signatures[0].isascii()
            or not hmac.compare_digest(self._signature(body), signatures[0])
        ):
            raise BusinessError(403, "INVALID_PAYMENT_NOTIFICATION", "渠道通知来源校验失败")
        try:
            notice = Notice.model_validate_json(body)
        except ValidationError:
            raise BusinessError(422, "INVALID_ARGUMENT", "渠道通知格式错误") from None
        result = self.query(notice.request_key, notice.provider_trade_no)
        if (notice.order_no, notice.amount) != (result.order_no, result.amount):
            raise BusinessError(409, "PAYMENT_MISMATCH", "通知与渠道订单或金额不一致")
        return result

    def refund(self, provider_trade_no: str, amount: str, request_key: str) -> TrustedRefundResult:
        validate_key(request_key)
        value = cents(amount)
        with self._connection(write=True) as db:
            row = db.execute("SELECT * FROM refund WHERE request_key=?", (request_key,)).fetchone()
            if row:
                if (row["trade_no"], row["cents"]) != (provider_trade_no, value):
                    raise conflict()
                return refund_result(row)
            payment = db.execute(
                "SELECT * FROM payment WHERE trade_no=?", (provider_trade_no,)
            ).fetchone()
            if not payment:
                raise BusinessError(404, "RESOURCE_NOT_FOUND", "原渠道交易不存在")
            if payment["status"] != PaymentStatus.SUCCEEDED:
                raise BusinessError(409, "STATE_CONFLICT", "仅成功付款可退款")
            reserved = db.execute(
                "SELECT COALESCE(SUM(cents),0) FROM refund WHERE trade_no=? AND status != ?",
                (provider_trade_no, RefundStatus.FAILED),
            ).fetchone()[0]
            if reserved + value > payment["cents"]:
                raise BusinessError(409, "REFUND_LIMIT_EXCEEDED", "超过该笔交易的可退余额")
            row = db.execute(
                "INSERT INTO refund VALUES (?, ?, ?, ?, ?, ?) RETURNING *",
                (
                    request_key,
                    "TEST-R-" + uuid4().hex,
                    provider_trade_no,
                    value,
                    REFUND_STATUS[self.refund_scenario],
                    now(),
                ),
            ).fetchone()
        if self.refund_scenario == Scenario.TIMEOUT:
            raise TimeoutError("退款渠道响应超时，请按原退款请求键查询")
        return refund_result(row)

    def query_refund(self, request_key: str) -> TrustedRefundResult:
        validate_key(request_key)
        with self._connection() as db:
            row = db.execute("SELECT * FROM refund WHERE request_key=?", (request_key,)).fetchone()
        if not row:
            raise BusinessError(404, "RESOURCE_NOT_FOUND", "渠道退款不存在")
        return refund_result(row)

    def settle_payment(self, request_key: str, *, succeeded: bool) -> TrustedPaymentResult:
        """Simulate a later provider decision for a pending/unknown transaction."""
        target = PaymentStatus.SUCCEEDED if succeeded else PaymentStatus.FAILED
        with self._connection(write=True) as db:
            db.execute(
                "UPDATE payment SET status=?, updated_at=? WHERE request_key=? AND status IN (?,?)",
                (target, now(), request_key, PaymentStatus.PROCESSING, PaymentStatus.UNKNOWN),
            )
        result = self.query(request_key, None)
        if result.status != target:
            raise BusinessError(409, "STATE_CONFLICT", "渠道支付已终结")
        return result

    def settle_refund(self, request_key: str, *, succeeded: bool) -> TrustedRefundResult:
        target = RefundStatus.CONFIRMED if succeeded else RefundStatus.FAILED
        with self._connection(write=True) as db:
            db.execute(
                "UPDATE refund SET status=?, updated_at=? WHERE request_key=? AND status IN (?,?)",
                (target, now(), request_key, RefundStatus.PENDING, RefundStatus.UNKNOWN),
            )
        result = self.query_refund(request_key)
        if result.status != target:
            raise BusinessError(409, "STATE_CONFLICT", "渠道退款已终结")
        return result


def get_payment_port() -> PaymentPort:
    return TestPaymentAdapter(settings.test_payment_db)
