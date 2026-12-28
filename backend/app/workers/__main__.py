"""Independent worker entry point. Register scheduled jobs here once implemented."""

from sqlalchemy import text

from app.db.session import SessionLocal

if __name__ == "__main__":
    with SessionLocal() as db:
        print("数据库版本", db.scalar(text("select version_num from alembic_version")))
        print("暂无定时任务，退出。")
