import os
import tempfile
from pathlib import Path

import pytest

tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_URL"] = "sqlite:///" + (Path(tmp.name) / "test.db").as_posix()
os.environ["APP_ENV"] = "test"
# Provider-specific tests install their own adapter and credentials.
os.environ["AMAP_WEB_SERVICE_KEY"] = ""


@pytest.fixture(scope="session", autouse=True)
def migrated():
    from alembic import command
    from alembic.config import Config

    from app.db.session import engine
    from app.seed import seed

    config = Config("alembic.ini")
    command.upgrade(config, "head")
    command.check(config)
    seed()
    seed()
    yield
    command.downgrade(config, "base")
    engine.dispose()
    tmp.cleanup()
