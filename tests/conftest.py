from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


@pytest.fixture()
def db(tmp_path, monkeypatch):
    """Each test gets an isolated on-disk database and the process singleton reset."""
    monkeypatch.setenv("DB_URL", f"file:{tmp_path / 'test.db'}")
    monkeypatch.setenv("DB_AUTH_TOKEN", "")
    import saqr_team.config as cfg
    from saqr_team.config import Config

    monkeypatch.setattr(cfg, "config", Config())
    from saqr_team import db as dbmod

    dbmod.reset_db()
    database = dbmod.get_db()
    database.migrate()
    yield database
    dbmod.reset_db()
