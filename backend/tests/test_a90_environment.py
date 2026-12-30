import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pytest


@pytest.mark.parametrize("source", ["environment", "dotenv"])
def test_production_development_setup_leaves_database_untouched(tmp_path, source):
    database = tmp_path / "release.db"
    env = os.environ.copy()
    env["DATABASE_URL"] = "sqlite:///" + database.as_posix()
    if source == "environment":
        env["APP_ENV"] = "production"
    else:
        env.pop("APP_ENV", None)
        (tmp_path / ".env").write_text("APP_ENV=production\n", encoding="utf-8")
    env["PYTHONIOENCODING"] = "utf-8"
    result = subprocess.run(
        [sys.executable, "-m", "app.seed", "--migrate"],
        cwd=tmp_path,
        check=False,
        env=env,
        capture_output=True,
        encoding="utf-8",
        timeout=30,
    )
    assert result.returncode != 0
    assert "仅允许在开发和测试环境写入样例" in result.stderr
    assert not database.exists()


def test_clean_development_setup_can_be_repeated(tmp_path):
    database = tmp_path / "dev.db"
    env = dict(os.environ, APP_ENV="development", DATABASE_URL="sqlite:///" + database.as_posix())
    for _ in range(2):
        subprocess.run(
            [sys.executable, "-m", "app.seed", "--migrate"],
            cwd=Path(__file__).resolve().parents[1],
            env=env,
            check=True,
            timeout=60,
        )
    with closing(sqlite3.connect(database)) as db:
        assert db.execute("SELECT role FROM user_account ORDER BY role").fetchall() == [
            ("ADMIN",),
            ("DRIVER",),
            ("PASSENGER",),
        ]


def test_production_install_from_template(tmp_path):
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from cryptography.fernet import Fernet
    from dotenv import dotenv_values

    backend = Path(__file__).resolve().parents[1]
    config = backend / "alembic.ini"
    template = (backend / ".env.production.example").read_text(encoding="utf-8")
    for name in ("IDENTITY_DOCUMENT_KEY", "TRIP_SHARE_KEY"):
        assert dotenv_values(backend / ".env.production.example").get(name) == ""
        template = template.replace(f"{name}=", f"{name}={Fernet.generate_key().decode()}")
    (tmp_path / ".env").write_text(template, encoding="utf-8")
    database = tmp_path / "release.db"
    env = dict(os.environ, DATABASE_URL="sqlite:///" + database.as_posix())
    for name in ("APP_ENV", "SMS_PROVIDER", "IDENTITY_DOCUMENT_KEY", "TRIP_SHARE_KEY"):
        env.pop(name, None)
    env["PRIVATE_FILE_ROOT"] = str(tmp_path / "private")
    for args in (["upgrade", "head"], ["check"]):
        subprocess.run(
            [sys.executable, "-m", "alembic", "-c", str(config), *args],
            cwd=tmp_path,
            env=env,
            check=True,
            timeout=60,
        )
    with closing(sqlite3.connect(database)) as db:
        head = ScriptDirectory.from_config(Config(str(config))).get_current_head()
        assert db.execute("SELECT version_num FROM alembic_version").fetchall() == [(head,)]
        assert db.execute("SELECT COUNT(*) FROM user_account").fetchone() == (0,)

    # Import the app in a fresh process so its route table uses the production template.
    smoke = """
from fastapi.testclient import TestClient
from app.core.config import settings
from app.main import app
from app.modules.auth.document_key import document_cipher
from app.modules.passenger.shares import _receipt_cipher

assert settings.identity_document_key and settings.trip_share_key
assert document_cipher().decrypt(document_cipher().encrypt(b"test")) == b"test"
assert _receipt_cipher().decrypt(_receipt_cipher().encrypt(b"test")) == b"test"
assert settings.sms_provider == "yunpian"
with TestClient(app) as client:
    health = client.get("/api/v1/health")
    assert health.status_code == 200 and health.json()["data"] == {"status": "ok", "demo": False}
    assert client.get("/api/v1/me").status_code == 401
    assert client.get("/api/v1/demo/route").status_code == 404
"""
    subprocess.run([sys.executable, "-c", smoke], cwd=tmp_path, env=env, check=True, timeout=60)
