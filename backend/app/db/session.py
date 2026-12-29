import sqlalchemy as sa
from sqlalchemy.orm import sessionmaker

from app.core.config import settings
from app.db.base import metadata

metadata()
engine = sa.create_engine(settings.database_url, pool_pre_ping=True, hide_parameters=True)


@sa.event.listens_for(engine, "connect")
def configure(connection, record):
    with_cursor = connection.cursor()
    try:
        if engine.dialect.name == "sqlite":
            with_cursor.execute("PRAGMA foreign_keys=ON")
        elif engine.dialect.name == "mysql":
            with_cursor.execute("SET time_zone = '+00:00'")
    finally:
        with_cursor.close()


SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as db:
        yield db
