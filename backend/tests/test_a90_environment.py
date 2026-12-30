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
