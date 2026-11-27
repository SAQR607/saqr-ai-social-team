"""Entry point for one Telegram update coming from the gateway.

Deduplicates on update_id (primary key), runs the command handler, enqueues any
work the command asked for, then sends the replies.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any, Callable

from ..config import config
from ..db import Database, get_db
from ..log import event
from ..orchestrator.queue import TaskQueue
from .commands import handle, update_from_client_payload

Sender = Callable[[str, list], int]


def _now() -> str:
    return datetime.now(config.tz).strftime("%Y-%m-%d %H:%M:%S")


def chat_id_of(update: dict[str, Any]) -> str:
    chat = (
        (update.get("message") or {}).get("chat")
        or (update.get("callback_query") or {}).get("message", {}).get("chat")
        or (update.get("callback_query") or {}).get("from")
    )
    return str(chat.get("id")) if chat else ""


def run(
    payload: dict[str, Any],
    *,
    db: Database | None = None,
    sender: Sender | None = None,
) -> dict[str, Any]:
    db = db or get_db()
    update = update_from_client_payload(payload)
    update_id = update.get("update_id")
    chat_id = chat_id_of(update)
    text = str((update.get("message") or {}).get("text") or "")[:500]

    if update_id is not None:
        inserted = db.execute(
            "INSERT OR IGNORE INTO telegram_commands(update_id, chat_id, from_user, text, status, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?)",
            (int(update_id), chat_id, str((update.get("message") or {}).get("from", {}).get("username") or ""),
             text, "running", _now(), _now()),
        )
        if inserted == 0:
            event("telegram.duplicate_ignored", update_id=update_id)
            return {"status": "duplicate"}

    replies = handle(update, db)

    enqueued: list[str] = []
    for reply in replies:
        for task_type, data in reply.enqueue:
            enqueued.append(TaskQueue(db).add(task_type, data))

    sent = 0
    if sender is not None and chat_id:
        sent = sender(chat_id, replies)

    if update_id is not None:
        db.execute(
            "UPDATE telegram_commands SET status='done', result=?, updated_at=? WHERE update_id=?",
            (json.dumps({"replies": len(replies), "sent": sent, "enqueued": enqueued}, ensure_ascii=False),
             _now(), int(update_id)),
        )
    event("telegram.handled", update_id=update_id, replies=len(replies), sent=sent)
    return {"status": "done", "replies": len(replies), "sent": sent, "enqueued": enqueued}


def main(payload_json: str, *, send: bool = True) -> dict[str, Any]:
    payload = json.loads(payload_json)
    sender = None
    if send:
        from .telegram import send as _send  # imported lazily: tests never need aiogram

        sender = _send
    return run(payload, sender=sender)
