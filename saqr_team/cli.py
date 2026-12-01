"""Single entry point for every job. `python -m saqr_team.cli <command>`."""

from __future__ import annotations

import argparse
import json
import sys

from .config import config, load_dotenv
from .db import get_db
from .log import event, setup
from .orchestrator.queue import ContentStore, TaskQueue
from .orchestrator.runner import run_batch
from .orchestrator.states import ContentStatus


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, default=str)


def cmd_migrate(_args) -> int:
    get_db().migrate()
    print("schema up to date")
    return 0


def cmd_health(_args) -> int:
    """Health check for the workflow: fails loudly when a dependency is missing."""
    db = get_db()
    report = {"ready": db.ping(), "components": config.ready(), "env": config.env,
              "publish_mode": db.publish_mode, "paused": db.paused}
    report["ready"] = report["ready"] and report["components"]["llm"]
    print(_json(report))
    event("health", **report["components"], ready=report["ready"])
    return 0 if report["ready"] else 1


def cmd_status(_args) -> int:
    db = get_db()
    queue = TaskQueue(db)
    store = ContentStore(db)
    print(_json({
        "publish_mode": db.publish_mode,
        "paused": db.paused,
        "active_tasks": queue.active(),
        "recent_errors": queue.recent_errors(5),
        "content_by_status": db.query(
            "SELECT status, COUNT(*) AS n FROM content_items GROUP BY status ORDER BY n DESC"
        ),
        "upcoming": store.upcoming()[:10],
    }))
    return 0


def cmd_mode(args) -> int:
    if args.value not in {"A", "B", "C"}:
        print("mode must be A, B or C", file=sys.stderr)
        return 2
    db = get_db()
    db.set_setting("publish_mode", args.value)
    event("mode.changed", value=args.value)
    print(f"publish mode = {args.value}")
    return 0


def cmd_task_add(args) -> int:
    payload = json.loads(args.payload) if args.payload else {}
    task_id = TaskQueue(get_db()).add(args.type, payload, agent=args.agent)
    print(task_id)
    return 0


def cmd_task_run(args) -> int:
    summary = run_batch(limit=args.limit, task_type=args.type)
    print(_json(summary))
    return 0 if summary["failed"] == 0 else 1


def cmd_plan_sample(_args) -> int:
    """Smoke test for the editorial pipeline: one draft item end to end."""
    store = ContentStore(get_db())
    content_id = store.create(
        pillar="P1", topic="بناء أول AI Agent في 10 دقائق", platform="both",
        format="post", objective="تعليمي عملي", audience="مطور مبتدئ",
        hook="لو عندك 10 دقايق، هتبني أول Agent ليك النهارده",
        body="…", status=ContentStatus.PLANNED,
    )
    store.transition(content_id, ContentStatus.DRAFTING, note="smoke test")
    print(content_id)
    return 0


def cmd_telegram_handle(args) -> int:
    from .bot.handler import main as telegram_main

    payload = args.payload or sys.stdin.read()
    result = telegram_main(payload, send=not args.no_send)
    print(_json(result))
    return 0 if result.get("status") in {"done", "duplicate"} else 1


def cmd_telegram_flush(_args) -> int:
    """Deliver every reply the pipelines wrote to telegram_replies (director answers,
    approval requests). Safe to run after every drain: sent rows are never re-sent."""
    from .bot.telegram import flush_pending

    result = flush_pending()
    print(_json(result))
    return 0


def main(argv: list[str] | None = None) -> int:
    # Windows consoles default to cp1252 and crash on Arabic output
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    load_dotenv()
    setup(config.log_level)
    parser = argparse.ArgumentParser(prog="saqr", description="SAQR AI Social Team CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("migrate", help="apply the database schema")
    sub.add_parser("health", help="dependency health check (exit 1 when not ready)")
    sub.add_parser("status", help="agents, queue, errors, upcoming content")

    p = sub.add_parser("mode", help="set publishing mode A/B/C")
    p.add_argument("value")

    p = sub.add_parser("task-add", help="enqueue a task")
    p.add_argument("type")
    p.add_argument("--payload", default="")
    p.add_argument("--agent", default=None)

    p = sub.add_parser("task-run", help="drain the task queue")
    p.add_argument("--type", default=None)
    p.add_argument("--limit", type=int, default=20)

    sub.add_parser("plan-sample", help="create one sample content item (smoke test)")

    p = sub.add_parser("telegram-handle", help="execute one Telegram update from the gateway")
    p.add_argument("--payload", default="", help="JSON update (or pipe on stdin)")
    p.add_argument("--no-send", action="store_true", help="compute replies without calling Telegram")

    sub.add_parser("telegram-flush", help="send pending replies (director answers, approval asks)")

    args = parser.parse_args(argv)
    handler = {
        "migrate": cmd_migrate, "health": cmd_health, "status": cmd_status,
        "mode": cmd_mode, "task-add": cmd_task_add, "task-run": cmd_task_run,
        "plan-sample": cmd_plan_sample, "telegram-handle": cmd_telegram_handle,
        "telegram-flush": cmd_telegram_flush,
    }[args.command]
    return handler(args)


if __name__ == "__main__":
    raise SystemExit(main())
