"""Task runner: claims a task, executes its handler, checkpoints, retries.

Handlers register by name in HANDLERS. Every agent pipeline (Phase 5+) is a handler,
so queueing, retry, resume and failure reporting are implemented once.
"""

from __future__ import annotations

import json
import time
import traceback
from typing import Any, Callable

from .. import memory
from ..config import config
from ..db import Database, get_db
from ..llm.router import RateLimitError
from ..log import event
from .queue import TaskQueue

Handler = Callable[[dict[str, Any], "TaskQueue"], dict[str, Any] | None]

HANDLERS: dict[str, Handler] = {}


def register(name: str) -> Callable[[Handler], Handler]:
    def wrap(fn: Handler) -> Handler:
        HANDLERS[name] = fn
        return fn

    return wrap


@register("health_check")
def _health_check(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    """Reference handler: proves the queue loop works before agents exist."""
    return {"ok": True, "env": config.env}


def run_one(task_type: str | None = None, *, db: Database | None = None) -> dict[str, Any] | None:
    """Claim and execute exactly one task. Returns a result summary or None."""
    from . import pipelines  # noqa: F401  - importing registers every agent handler

    db = db or get_db()
    queue = TaskQueue(db)
    task = queue.claim(task_type)
    if task is None:
        return {"claimed": None}
    handler = HANDLERS.get(task["type"])
    if handler is None:
        queue.fail(task["id"], f"no handler registered for task type {task['type']!r}")
        event("task.no_handler", task_id=task["id"], type=task["type"])
        return {"claimed": task["id"], "status": "failed", "error": "no handler"}

    event("task.start", task_id=task["id"], type=task["type"], attempt=task["attempts"])
    memory.record_task_event(db, task["id"], "claimed",
                             {"type": task["type"], "attempt": task["attempts"]})
    started = time.monotonic()
    try:
        result = handler(task, queue) or {}
        queue.done(task["id"], result)
        memory.record_task_event(db, task["id"], "output",
                                 {"result": json.dumps(result, ensure_ascii=False,
                                                      default=str)[:4000]})
        event("task.done", task_id=task["id"], seconds=round(time.monotonic() - started, 2))
        return {"claimed": task["id"], "status": "done", "result": result}
    except RateLimitError as exc:
        # capacity problem, not a task defect: wait for the provider window
        # instead of burning attempts toward parked-failed
        queue.defer(task["id"], f"{type(exc).__name__}: {exc}")
        memory.record_task_event(db, task["id"], "deferred",
                                 {"limit_type": exc.limit_type,
                                  "retry_after": exc.retry_after})
        event("task.deferred", task_id=task["id"], limit_type=exc.limit_type,
              retry_after=exc.retry_after)
        return {"claimed": task["id"], "status": "deferred", "error": str(exc)}
    except Exception as exc:  # one bad task must never kill the workflow
        status = queue.fail(task["id"], f"{type(exc).__name__}: {exc}")
        memory.record_task_event(db, task["id"], "error",
                                 {"type": type(exc).__name__, "error": str(exc)[:500],
                                  "status": str(status)})
        db.execute(
            "INSERT INTO errors(component, message, context_json, created_at) VALUES(?,?,?,?)",
            (
                f"task:{task['type']}",
                str(exc)[:1000],
                json.dumps({"task_id": task["id"], "traceback": traceback.format_exc(limit=4)}),
                config.now().strftime("%Y-%m-%d %H:%M:%S"),
            ),
        )
        event("task.error", task_id=task["id"], status=str(status), error=str(exc)[:300])
        return {"claimed": task["id"], "status": str(status), "error": str(exc)}


def run_batch(limit: int = 20, task_type: str | None = None, *, db: Database | None = None) -> dict[str, Any]:
    """Drain the queue up to `limit` tasks. A task is executed at most once per batch -
    immediate retries belong to the next run, so one bad task cannot spin this loop."""
    db = db or get_db()
    TaskQueue(db).requeue_stale()  # resume runs whose workflow died (checkpoint-fresh ones are safe)
    TaskQueue(db).requeue_deferred()  # capacity may be back since the last run
    summary = {"done": 0, "failed": 0, "claimed": 0}
    seen: set[str] = set()
    for _ in range(limit):
        outcome = run_one(task_type, db=db)
        if not outcome or outcome.get("claimed") is None:
            break
        task_id = outcome["claimed"]
        if task_id in seen:
            break
        seen.add(task_id)
        summary["claimed"] += 1
        status = outcome.get("status")
        key = "done" if status == "done" else ("deferred" if status == "deferred" else "failed")
        summary[key] = summary.get(key, 0) + 1
    return summary
