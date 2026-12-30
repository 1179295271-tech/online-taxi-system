"""Independent worker entry point. Register scheduled jobs here once implemented."""

import argparse

from sqlalchemy import text

from app.core.http import BusinessError
from app.db.session import SessionLocal
from app.integrations.payment.adapter import get_payment_port
from app.modules.order.payment import reconcile_pending

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="业务后台任务（单次扫描）")
    parser.add_argument("--reconcile-payments", action="store_true", help="按原渠道请求键恢复未决支付")
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    if not 1 <= args.limit <= 1000:
        parser.error("limit 必须在 1 到 1000 之间")
    with SessionLocal() as db:
        print("数据库版本", db.scalar(text("select version_num from alembic_version")))
        if args.reconcile_payments:
            try:
                port = get_payment_port()
            except BusinessError:
                port = None
            for outcome in reconcile_pending(db, port, args.limit):
                print("支付", outcome["payment_id"], outcome.get("status") or outcome["review_code"])
        else:
            print("使用 --reconcile-payments 单次恢复未决支付；尚未注册定时调度。")
