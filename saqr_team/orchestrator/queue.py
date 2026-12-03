"""Task queue + content items. Structured handoffs between agents live here,
not in free-form conversation."""

from __future__ import annotations

import hashlib
import json
import uuid
from datetime import timedelta
from typing import Any, Iterable

from ..config import config
from ..db import Database, get_db
from .states import Approval, ContentStatus, TaskStatus, assert_transition


def _now() -> str:
    return config.now().strftime("%Y-%m-%d %H:%M:%S")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def new_id(prefix: str) -> str:
    return f"{prefix}-{config.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"


# --------------------------------------------------------------------------- #
# Task queue
# --------------------------------------------------------------------------- #
class TaskQueue:
    def __init__(self, db: Database | None = None) -> None:
        self.db = db or get_db()

    def add(
        self,
        task_type: str,
        payload: dict[str, Any] | None = None,
        *,
        agent: str | None = None,
        content_id: str | None = None,
        max_attempts: int = 3,
    ) -> str:
        task_id = new_id("TSK")
        self.db.execute(
            "INSERT INTO tasks(id, type, payload_json, status, agent, content_id, max_attempts, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (task_id, task_type, _json(payload or {}), TaskStatus.QUEUED, agent, content_id,
             max_attempts, _now(), _now()),
        )
        return task_id

    def claim(self, task_type: str | None = None) -> dict[str, Any] | None:
        """Atomically take the oldest runnable task. A re-run can never double-claim."""
        where = "status = 'queued'"
        params: list[Any] = []
        if task_type:
            where += " AND type = ?"
            params.append(task_type)
        row = self.db.one(
            f"SELECT * FROM tasks WHERE {where} ORDER BY created_at ASC, id ASC LIMIT 1", params
        )
        if not row:
            return None
        changed = self.db.execute(
            "UPDATE tasks SET status='running', attempts=attempts+1, updated_at=? "
            "WHERE id=? AND status='queued'",
            (_now(), row["id"]),
        )
        if changed != 1:  # lost the race - somebody else claimed it
            return None
        task = self._hydrate(row, attempts=row["attempts"] + 1)
        task["status"] = TaskStatus.RUNNING  # the SELECT happened before the UPDATE
        return task

    @staticmethod
    def _hydrate(row: dict[str, Any], attempts: int | None = None) -> dict[str, Any]:
        out = dict(row)
        out["payload"] = json.loads(out.pop("payload_json") or "{}")
        out["checkpoint"] = json.loads(out.pop("checkpoint_json") or "{}")
        if attempts is not None:
            out["attempts"] = attempts
        return out

    def requeue_failed(self, task_id: str | None = None) -> int:
        """Put parked-failed tasks back in the queue (operator action after a bugfix)."""
        if task_id:
            return self.db.execute(
                "UPDATE tasks SET status='queued', attempts=0, error=NULL, updated_at=? "
                "WHERE id=? AND status='failed'", (_now(), task_id))
        return self.db.execute(
            "UPDATE tasks SET status='queued', attempts=0, error=NULL, updated_at=? "
            "WHERE status='failed'", (_now(),))

    def requeue_stale(self, minutes: int = 60) -> int:
        """Requeue tasks stuck in 'running' (their workflow was killed).

        Safe against duplicate execution: handlers keep their checkpoint fresh
        via checkpoint(), so only genuinely dead runs - no update for `minutes`
        - are returned to the queue, and claim() stays atomic.
        """
        cutoff = config.now() - timedelta(minutes=minutes)
        changed = self.db.execute(
            "UPDATE tasks SET status='queued', updated_at=? "
            "WHERE status='running' AND updated_at < ?",
            (_now(), cutoff.strftime("%Y-%m-%d %H:%M:%S")),
        )
        if changed:
            from ..log import event
            event("queue.requeued_stale", count=changed, minutes=minutes)
        return changed

    def get(self, task_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM tasks WHERE id=?", (task_id,))
        return self._hydrate(row) if row else None

    def checkpoint(self, task_id: str, data: dict[str, Any]) -> None:
        """Persist partial progress so a retry resumes instead of restarting."""
        current = json.loads(
            (self.db.one("SELECT checkpoint_json FROM tasks WHERE id=?", (task_id,)) or {})
            .get("checkpoint_json", "{}")
        )
        current.update(data)
        self.db.execute(
            "UPDATE tasks SET checkpoint_json=?, updated_at=? WHERE id=?", (_json(current), _now(), task_id)
        )

    def done(self, task_id: str, result: dict[str, Any] | None = None) -> None:
        if result:
            self.checkpoint(task_id, {"result": result})
        self.db.execute(
            "UPDATE tasks SET status='done', error=NULL, updated_at=? WHERE id=?", (_now(), task_id)
        )

    def defer(self, task_id: str, error: str) -> TaskStatus:
        """Rate-limited: park as 'deferred' WITHOUT burning an attempt.

        Capacity problems are environmental - the task must survive until the
        provider window resets instead of parking after max_attempts. The next
        batch requeues it via requeue_deferred().
        """
        self.db.execute(
            "UPDATE tasks SET status='deferred', attempts=MAX(attempts-1,0), error=?, "
            "updated_at=? WHERE id=? AND status='running'",
            (error[:2000], _now(), task_id))
        return TaskStatus.DEFERRED

    def requeue_deferred(self) -> int:
        """Return tasks deferred by an earlier run to the queue (capacity may be back)."""
        return self.db.execute(
            "UPDATE tasks SET status='queued', updated_at=? WHERE status='deferred'",
            (_now(),))

    def fail(self, task_id: str, error: str) -> TaskStatus:
        """Retry until max_attempts, then park as failed with the checkpoint intact."""
        row = self.db.one("SELECT attempts, max_attempts FROM tasks WHERE id=?", (task_id,))
        if not row:
            raise KeyError(task_id)
        if row["attempts"] >= row["max_attempts"]:
            self.db.execute(
                "UPDATE tasks SET status='failed', error=?, updated_at=? WHERE id=?",
                (error[:2000], _now(), task_id),
            )
            return TaskStatus.FAILED
        self.db.execute(
            "UPDATE tasks SET status='queued', error=?, updated_at=? WHERE id=?",
            (error[:2000], _now(), task_id),
        )
        return TaskStatus.QUEUED

    def active(self) -> list[dict[str, Any]]:
        rows = self.db.query(
            "SELECT id, type, status, attempts, updated_at FROM tasks "
            "WHERE status IN ('queued','running') ORDER BY created_at"
        )
        return rows

    def recent_errors(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT id, type, attempts, error, updated_at FROM tasks "
            "WHERE status='failed' ORDER BY updated_at DESC LIMIT ?", (limit,)
        )


# --------------------------------------------------------------------------- #
# Content items
# --------------------------------------------------------------------------- #
class ContentStore:
    REQUIRED_FIELDS = ("pillar", "topic", "platform", "format", "objective")

    def __init__(self, db: Database | None = None) -> None:
        self.db = db or get_db()

    def create(self, **fields: Any) -> str:
        missing = [f for f in self.REQUIRED_FIELDS if not fields.get(f)]
        if missing:
            raise ValueError(f"content item missing required fields: {', '.join(missing)}")
        content_id = fields.pop("id", None) or new_id("CNT")
        fields.setdefault("status", ContentStatus.IDEA)
        fields.setdefault("approval", Approval.NONE)
        fields.setdefault("source_refs", [])
        fields.setdefault("qc_json", {})
        cols = ["id"] + list(fields.keys())
        placeholders = ",".join("?" for _ in cols)
        values = []
        for _key, value in fields.items():
            values.append(_json(value) if isinstance(value, (dict, list)) else value)
        self.db.execute(
            f"INSERT INTO content_items({','.join(cols)}) VALUES({placeholders})",
            (content_id, *values),
        )
        self.db.execute(
            "INSERT INTO content_versions(content_id, version, body, hook, created_at)"
            " VALUES(?,?,?,?,?)",
            (content_id, 1, fields.get("body", ""), fields.get("hook", ""), _now()),
        )
        return content_id

    def get(self, content_id: str) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM content_items WHERE id=?", (content_id,))
        if row:
            row["source_refs"] = json.loads(row.get("source_refs") or "[]")
            row["qc_json"] = json.loads(row.get("qc_json") or "{}")
        return row

    def transition(self, content_id: str, target: ContentStatus | str, *, note: str = "") -> None:
        item = self.get(content_id)
        if not item:
            raise KeyError(content_id)
        if item["status"] in {ContentStatus.PUBLISHED, ContentStatus.ANALYZED}:
            # published items may only move forward - guards against republish loops
            if target not in {ContentStatus.ANALYZED, ContentStatus.FAILED}:
                raise ValueError(f"{content_id} already published ({item['status']})")
        assert_transition(item["status"], target)
        self.db.execute(
            "UPDATE content_items SET status=?, updated_at=? WHERE id=?", (str(target), _now(), content_id)
        )
        if note:
            self.db.execute(
                "INSERT INTO decisions(id, agent, decision, justification, refs, created_at)"
                " VALUES(?,?,?,?,?,?)",
                (new_id("DEC"), "orchestrator", f"{content_id} -> {target}", note, "[]", _now()),
            )

    def set_approval(self, content_id: str, approval: Approval | str) -> None:
        self.db.execute(
            "UPDATE content_items SET approval=?, approval_mode=?, updated_at=? WHERE id=?",
            (str(approval), self.db.publish_mode, _now(), content_id),
        )

    def version(self, content_id: str, body: str, hook: str = "", edited_by: str = "agent",
                 reason: str = "") -> int:
        row = self.db.one("SELECT MAX(version) AS v FROM content_versions WHERE content_id=?",
                          (content_id,))
        next_version = int(row["v"] or 0) + 1
        self.db.execute(
            "INSERT INTO content_versions(content_id, version, body, hook, edited_by, reason, created_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (content_id, next_version, body, hook, edited_by, reason, _now()),
        )
        self.db.execute(
            "UPDATE content_items SET body=?, hook=?, version=?, updated_at=? WHERE id=?",
            (body, hook, next_version, _now(), content_id),
        )
        return next_version

    def due(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.db.query(
            "SELECT * FROM content_items WHERE status IN ('SCHEDULED','APPROVED') "
            "AND (scheduled_at IS NULL OR scheduled_at <= ?) ORDER BY priority, scheduled_at LIMIT ?",
            (_now(), limit),
        )

    def upcoming(self, days: int = 7) -> list[dict[str, Any]]:
        horizon = config.now().strftime("%Y-%m-%d %H:%M:%S")
        return self.db.query(
            "SELECT id, pillar, topic, platform, format, status, scheduled_at, priority, hook "
            "FROM content_items WHERE status NOT IN ('ARCHIVED','REJECTED') "
            "AND (scheduled_at IS NULL OR scheduled_at >= ?) ORDER BY scheduled_at, priority LIMIT 50",
            (horizon,),
        )[: 50 * days // days]


# --------------------------------------------------------------------------- #
# Duplicate-publish guard
# --------------------------------------------------------------------------- #
def dedupe_key(platform: str, content_id: str, slot: str) -> str:
    raw = f"{platform}|{content_id}|{slot}".encode("utf-8")
    return hashlib.sha1(raw).hexdigest()


def already_published(db: Database, key: str) -> bool:
    return db.one("SELECT 1 AS x FROM publish_log WHERE dedupe_key=?", (key,)) is not None


def record_publish(
    db: Database,
    content_id: str,
    platform: str,
    external_id: str | None,
    slot: str,
    status: str = "published",
    response: dict[str, Any] | None = None,
) -> bool:
    """Returns False when this exact publish already happened (duplicate attempt)."""
    key = dedupe_key(platform, content_id, slot)
    if already_published(db, key):
        return False
    db.execute(
        "INSERT INTO publish_log(content_id, platform, external_id, dedupe_key, status, response, published_at)"
        " VALUES(?,?,?,?,?,?,?)",
        (content_id, platform, external_id, key, status, _json(response or {}), _now()),
    )
    return True


def iter_publishable(items: Iterable[dict[str, Any]]) -> Iterable[dict[str, Any]]:
    for item in items:
        if item.get("status") in {ContentStatus.SCHEDULED, ContentStatus.APPROVED}:
            yield item
