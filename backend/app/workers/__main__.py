"""Independent worker entry point. Register scheduled jobs here once implemented."""

import argparse
import time
from collections import Counter

from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.http import BusinessError
from app.db.session import SessionLocal
from app.integrations.payment.adapter import get_payment_port
from app.modules.order import demo_journey
from app.modules.order.dispatch import Proposal
from app.modules.order.payment import reconcile_pending
from app.modules.order.refund import reconcile_pending as reconcile_refunds
from app.modules.order.schedule import scan
from app.workers.outbox import publish_pending


def report_dispatch(plan: Proposal) -> None:
    if not plan.suggestions and not plan.result.unmatched:
        return
    waiting = Counter(item.reason for item in plan.result.unmatched)
    if plan.retry_reason:
        waiting[plan.retry_reason] += len(plan.suggestions) - plan.committed
    print(
        "派单",
        plan.result.algorithm_version,
        "已提交",
        plan.committed,
        "等待",
        dict(waiting),
        flush=True,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="业务后台任务（单次扫描）")
    parser.add_argument("--reconcile-payments", action="store_true", help="按原渠道请求键恢复未决支付")
    parser.add_argument("--reconcile-refunds", action="store_true", help="按原渠道请求键恢复未决退款")
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--scan-orders", action="store_true", help="扫描预约、指派超时和最终接单期限")
    parser.add_argument("--publish-events", action="store_true", help="扫描已提交事件并发送给 A06")
    parser.add_argument("--watch", action="store_true", help="每2秒重复扫描，Ctrl+C退出")
    args = parser.parse_args()
    if not 1 <= args.limit <= 1000:
        parser.error("limit 必须在 1 到 1000 之间")
    if args.watch and not (args.scan_orders or args.publish_events):
        parser.error("--watch 需要 --scan-orders 或 --publish-events")
    if args.scan_orders or args.publish_events:
        try:
            while True:
                started = time.monotonic()
                if args.scan_orders:
                    with SessionLocal() as db:
                        for outcome in scan(db, limit=args.limit, report=report_dispatch):
                            print("订单", outcome["order_id"], outcome["event"], flush=True)
                    with SessionLocal() as db:
                        demo_journey.scan(db)
                if args.publish_events:
                    try:
                        published, deferred = publish_pending(args.limit)
                    except SQLAlchemyError:
                        if not args.watch:
                            raise
                        print("事件数据库暂不可用，将重新扫描", flush=True)
                    else:
                        if published or deferred or not args.watch:
                            print(f"事件已确认 {published}，待重试 {deferred}", flush=True)
                        if deferred and not args.watch:
                            raise SystemExit(1)
                if not args.watch:
                    break
                time.sleep(max(0, 2 - (time.monotonic() - started)))
        except KeyboardInterrupt:
            pass
    with SessionLocal() as db:
        print("数据库版本", db.scalar(text("select version_num from alembic_version")))
        if args.reconcile_payments or args.reconcile_refunds:
            try:
                port = get_payment_port()
            except BusinessError:
                port = None
            if args.reconcile_payments:
                for outcome in reconcile_pending(db, port, args.limit):
                    print("支付", outcome["payment_id"], outcome.get("status") or outcome["review_code"])
            if args.reconcile_refunds:
                for outcome in reconcile_refunds(db, port, args.limit):
                    print("退款", outcome["refund_id"], outcome.get("status") or outcome["review_code"])
        elif not (args.scan_orders or args.publish_events):
            print(
                "使用 --reconcile-payments/--reconcile-refunds 恢复支付/退款；--scan-orders 扫描订单，--publish-events 发布事件。"
            )
