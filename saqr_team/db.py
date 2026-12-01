"""Persistent storage. One driver (libSQL) for the local file and for Turso,
so tests and production run byte-identical SQL."""

from __future__ import annotations

import os
import threading
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Sequence

import libsql

from . import config as config_module
from .log import event, register_secret, setup

setup()
SCHEMA_PATH = Path(__file__).with_name("schema.sql")

Row = dict[str, Any]


class DBError(RuntimeError):
    pass


class Database:
    def __init__(self, url: str | None = None, token: str | None = None) -> None:
        # read through the module so tests can swap saqr_team.config.config
        self.url = url if url is not None else config_module.config.db_url
        self.token = token if token is not None else config_module.config.db_token
        if self.token:
            register_secret(self.token)
        self._lock = threading.Lock()
        self._conn = self._connect()

    # -- connection ---------------------------------------------------------
    def _connect(self):
        try:
            if self.url.startswith(("libsql://", "http://", "https://")):
                if not self.token:
                    raise DBError(f"DB_AUTH_TOKEN required for remote url {self.url.split('//')[0]}//***")
                return libsql.connect(self.url, auth_token=self.token)
            path = self.url[5:] if self.url.startswith("file:") else self.url
            if path not in (":memory:", ""):
                Path(path).parent.mkdir(parents=True, exist_ok=True)
            return libsql.connect(f"file:{path}")
        except DBError:
            raise
        except Exception as exc:  # pragma: no cover - connection surface
            raise DBError(f"cannot open database: {type(exc).__name__}") from exc

    def ping(self) -> bool:
        row = self.one("SELECT 1 AS ok")
        return bool(row and row["ok"] == 1)

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except Exception:
                pass

    # -- queries ------------------------------------------------------------
    @staticmethod
    def _rows(cur) -> list[Row]:
        description = getattr(cur, "description", None) or ()
        # SQLite preserves the DECLARED column case (production strategic_memories
        # returns 'KEY'); row lookups are lowercase everywhere - normalize here
        # so one odd table can't KeyError the whole pipeline.
        cols = [str(c[0]).lower() for c in description]
        return [dict(zip(cols, r, strict=False)) for r in cur.fetchall()]

    def query(self, sql: str, params: Sequence[Any] = ()) -> list[Row]:
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            return self._rows(cur)

    def one(self, sql: str, params: Sequence[Any] = ()) -> Row | None:
        rows = self.query(sql, params)
        return rows[0] if rows else None

    def execute(self, sql: str, params: Sequence[Any] = ()) -> int:
        """INSERT/UPDATE/DELETE. Returns affected row count; commits immediately."""
        with self._lock:
            cur = self._conn.execute(sql, tuple(params))
            changed = getattr(cur, "rowcount", 0) or 0
            self._conn.commit()
            return int(changed)

    def executescript(self, script: str) -> None:
        with self._lock:
            self._conn.executescript(script)
            self._conn.commit()

    @contextmanager
    def tx(self) -> Iterator[None]:
        """Atomic block. A failure rolls back - no partial writes on a crash."""
        with self._lock:
            try:
                yield
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    # -- schema -------------------------------------------------------------
    def migrate(self) -> None:
        self.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        event("db.migrated", url=self.url.split("//")[0] + "//" if "//" in self.url else "file")

    # -- settings -----------------------------------------------------------
    def get_setting(self, key: str, default: str | None = None) -> str | None:
        row = self.one("SELECT value FROM settings WHERE key = ?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.execute(
            "INSERT INTO settings(key, value, updated_at) VALUES(?,?,datetime('now')) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=datetime('now')",
            (key, value),
        )

    @property
    def publish_mode(self) -> str:
        value = self.get_setting("publish_mode")
        return value if value in {"A", "B", "C"} else config_module.config.publish_mode

    @property
    def paused(self) -> bool:
        return self.get_setting("paused", "0") == "1"


_db: Database | None = None
_db_lock = threading.Lock()


def get_db() -> Database:
    """Process-wide singleton so a workflow opens one connection."""
    global _db
    with _db_lock:
        if _db is None:
            _db = Database()
        return _db


def reset_db() -> None:
    """Tests only: drop the singleton so a new DB_URL takes effect."""
    global _db
    with _db_lock:
        if _db is not None:
            _db.close()
        _db = None


def db_url_from_env() -> str:
    return os.getenv("DB_URL", config_module.config.db_url)
