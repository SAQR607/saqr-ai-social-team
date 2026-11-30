"""Persistent AI memory - the DATABASE is the source of truth, never an LLM provider.

Everything here survives provider switches, GitHub Actions restarts and app
restarts because it is plain rows in the project's single libSQL database:

- conversations/messages  - owner <-> Executive Director, append-only
- memory_summaries        - supplementary digests; originals are never deleted
- agent_memories         - per-agent private memory ((agent, key) isolation)
- strategic_memories     - global shared memory every agent reads
- task_events            - append-only execution trail next to tasks.checkpoint_json
- provider_usage         - honest per-day token/requests/rate-limited counts

`build_context()` reconstructs a relevant slice of that record before every LLM
request: the whole archive is preserved, only the slice is sent.
"""

from __future__ import annotations

import json
from typing import Any

from .config import config
from .db import Database
from .log import event, scrub

# context budget: never dump the archive into a prompt
CONTEXT_RECENT_MESSAGES = 12
CONTEXT_BUDGET_CHARS = 6000
STRATEGIC_VALUE_CAP = 1500   # per entry inside the context (full value stays in the DB)
MESSAGE_CAP = 800            # per message inside the context
RECENT_DECISIONS = 5
RECENT_SUMMARIES = 2


def _now() -> str:
    return config.now().strftime("%Y-%m-%d %H:%M:%S")


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _loads(text: str | None, default: Any) -> Any:
    try:
        return json.loads(text or "")
    except (TypeError, ValueError, json.JSONDecodeError):
        return default


def _last_id(db: Database) -> int:
    row = db.query("SELECT last_insert_rowid() AS id")
    return int(row[0]["id"]) if row else 0


# --------------------------------------------------------------------------- #
# Conversation memory (append-only; nothing here ever deletes)
# --------------------------------------------------------------------------- #
def ensure_conversation(db: Database, conv_id: str | None = None, *,
                         kind: str = "director", title: str = "") -> str:
    if not conv_id:
        return active_conversation(db, kind)
    row = db.one("SELECT id FROM conversations WHERE id=?", (conv_id,))
    if not row:
        db.execute("INSERT INTO conversations(id, kind, title) VALUES(?,?,?)",
                   (conv_id, kind, title))
    return conv_id


def active_conversation(db: Database, kind: str = "director") -> str:
    """One stable conversation id per kind, stored in settings - it does not
    change when the provider behind it changes."""
    key = f"conversation:{kind}"
    conv_id = db.get_setting(key)
    if not conv_id:
        from .orchestrator.queue import new_id  # local import: queue imports db, not memory
        conv_id = new_id("CON")
        db.set_setting(key, conv_id)
        db.execute("INSERT INTO conversations(id, kind) VALUES(?,?)", (conv_id, kind))
        event("memory.conversation_opened", kind=kind, conversation_id=conv_id)
    return conv_id


def append_message(db: Database, conversation_id: str, role: str, content: str, *,
                   provider: str | None = None, model: str | None = None,
                   tool_calls: list | None = None,
                   tool_results: list | None = None) -> int:
    """Persist one message. Secrets are scrubbed; nothing is ever removed later."""
    ensure_conversation(db, conversation_id)
    text = scrub(str(content))
    db.execute(
        "INSERT INTO messages(conversation_id, role, content, tool_calls_json,"
        " tool_results_json, provider, model, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (conversation_id, role, text, _json(tool_calls or []), _json(tool_results or []),
         provider, model, _now()),
    )
    db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (_now(), conversation_id))
    return _last_id(db)


def recent_messages(db: Database, conversation_id: str, limit: int = CONTEXT_RECENT_MESSAGES) -> list[dict]:
    rows = db.query(
        "SELECT id, role, content, provider, model, created_at FROM messages"
        " WHERE conversation_id=? ORDER BY id DESC LIMIT ?",
        (conversation_id, limit),
    )
    return [dict(r) for r in reversed(rows)]  # chronological


def count_messages(db: Database, conversation_id: str) -> int:
    row = db.one("SELECT COUNT(*) AS n FROM messages WHERE conversation_id=?", (conversation_id,))
    return int(row["n"]) if row else 0


def add_summary(db: Database, content: str, *, conversation_id: str | None = None,
                scope: str = "conversation") -> int:
    """A summary is ADDITIONAL context - the original rows stay untouched."""
    db.execute(
        "INSERT INTO memory_summaries(conversation_id, scope, content) VALUES(?,?,?)",
        (conversation_id, scope, scrub(str(content))),
    )
    event("memory.summary_added", scope=scope, conversation_id=conversation_id)
    return _last_id(db)


def latest_summaries(db: Database, conversation_id: str | None = None,
                     limit: int = RECENT_SUMMARIES) -> list[str]:
    if conversation_id:
        rows = db.query(
            "SELECT content FROM memory_summaries WHERE conversation_id=?"
            " ORDER BY id DESC LIMIT ?", (conversation_id, limit))
    else:
        rows = db.query(
            "SELECT content FROM memory_summaries WHERE conversation_id IS NULL"
            " ORDER BY id DESC LIMIT ?", (limit,))
    return [r["content"] for r in rows]


# --------------------------------------------------------------------------- #
# Global strategic memory (shared by every agent)
# --------------------------------------------------------------------------- #
def strategic_set(db: Database, key: str, value: Any, source: str = "") -> None:
    db.execute(
        "INSERT INTO strategic_memories(key, value_json, source, updated_at) VALUES(?,?,?,?)"
        " ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json,"
        " source=excluded.source, updated_at=excluded.updated_at",
        (key, _json(value), source, _now()),
    )


def strategic_all(db: Database) -> dict[str, Any]:
    return {r["key"]: _loads(r["value_json"], r["value_json"])
            for r in db.query("SELECT key, value_json FROM strategic_memories")}


def ensure_strategic_seed(db: Database) -> None:
    """Seed the shared memory once from the files that are its source of truth."""
    existing = {r["key"] for r in db.query("SELECT key FROM strategic_memories")}
    from pathlib import Path

    from .agents.brand import BRAND
    seeded = []
    if "brand_profile" not in existing:
        strategic_set(db, "brand_profile", BRAND, source="saqr_team/agents/brand.py")
        seeded.append("brand_profile")
    if "visual_identity" not in existing:
        doc = Path(__file__).resolve().parents[1] / "docs" / "BRAND_VISUAL_IDENTITY.md"
        if doc.exists():
            strategic_set(db, "visual_identity", doc.read_text(encoding="utf-8"),
                          source="docs/BRAND_VISUAL_IDENTITY.md")
            seeded.append("visual_identity")
    if seeded:
        event("memory.strategic_seeded", keys=seeded)


# --------------------------------------------------------------------------- #
# Individual agent memory (isolation is the (agent, key) primary key)
# --------------------------------------------------------------------------- #
def remember(db: Database, agent: str, key: str, value: Any) -> None:
    db.execute(
        "INSERT INTO agent_memories(agent, key, value_json, updated_at) VALUES(?,?,?,?)"
        " ON CONFLICT(agent, key) DO UPDATE SET value_json=excluded.value_json,"
        " updated_at=excluded.updated_at",
        (agent, key, _json(value), _now()),
    )


def recall(db: Database, agent: str, key: str | None = None) -> dict[str, Any]:
    """Only the calling agent's own rows - never another agent's."""
    if key:
        row = db.one("SELECT value_json FROM agent_memories WHERE agent=? AND key=?",
                     (agent, key))
        return {key: _loads(row["value_json"], None)} if row else {}
    rows = db.query("SELECT key, value_json FROM agent_memories WHERE agent=? ORDER BY key",
                    (agent,))
    return {r["key"]: _loads(r["value_json"], None) for r in rows}


# --------------------------------------------------------------------------- #
# Task execution memory (history trail; state itself lives in `tasks`)
# --------------------------------------------------------------------------- #
def record_task_event(db: Database, task_id: str, name: str, data: dict | None = None) -> None:
    db.execute(
        "INSERT INTO task_events(task_id, event, data_json) VALUES(?,?,?)",
        (task_id, name, _json(data or {})),
    )


def task_events(db: Database, task_id: str) -> list[dict]:
    rows = db.query(
        "SELECT event, data_json, created_at FROM task_events WHERE task_id=? ORDER BY id",
        (task_id,))
    return [{"event": r["event"], "data": _loads(r["data_json"], {}),
             "created_at": r["created_at"]} for r in rows]


# --------------------------------------------------------------------------- #
# Provider usage (free-quota monitoring; rate limits counted honestly)
# --------------------------------------------------------------------------- #
def record_usage(db: Database, provider: str, model: str, *,
                 prompt_tokens: int = 0, completion_tokens: int = 0,
                 rate_limited: bool = False) -> None:
    day = config.now().strftime("%Y-%m-%d")  # project day (Africa/Cairo), consistent everywhere
    db.execute(
        "INSERT INTO provider_usage(day, provider, model, requests, prompt_tokens,"
        " completion_tokens, rate_limited) VALUES(?, ?, ?, 1, ?, ?, ?)"
        " ON CONFLICT(day, provider, model) DO UPDATE SET"
        " requests=requests+1, prompt_tokens=prompt_tokens+excluded.prompt_tokens,"
        " completion_tokens=completion_tokens+excluded.completion_tokens,"
        " rate_limited=rate_limited+excluded.rate_limited",
        (day, provider, model, int(prompt_tokens), int(completion_tokens),
         1 if rate_limited else 0),
    )


def usage_report(db: Database, days: int = 7) -> list[dict]:
    rows = db.query(
        "SELECT day, provider, model, requests, prompt_tokens, completion_tokens, rate_limited"
        " FROM provider_usage WHERE day >= date('now', ?) ORDER BY day DESC, provider",
        (f"-{days} days",))
    return [dict(r) for r in rows]


# --------------------------------------------------------------------------- #
# Context reconstruction - the slice that goes to the model, not the archive
# --------------------------------------------------------------------------- #
def build_context(db: Database, *, conversation_id: str | None = None,
                  agent: str | None = None, task_state: dict | Any | None = None,
                  recent: int = CONTEXT_RECENT_MESSAGES,
                  budget_chars: int = CONTEXT_BUDGET_CHARS) -> str:
    ensure_strategic_seed(db)
    parts: list[str] = []

    strategic = strategic_all(db)
    if strategic:
        block = "\n".join(f"- {k}: {str(v)[:STRATEGIC_VALUE_CAP]}" for k, v in strategic.items())
        parts.append("## ذاكرة التنظيم المشتركة\n" + block)

    if agent:
        memory = recall(db, agent)
        if memory:
            block = "\n".join(f"- {k}: {str(v)[:STRATEGIC_VALUE_CAP]}" for k, v in memory.items())
            parts.append(f"## ذاكرة هذا الوكيل ({agent})\n" + block)

    decisions = db.query(
        "SELECT decision, justification FROM decisions ORDER BY created_at DESC, id DESC LIMIT ?",
        (RECENT_DECISIONS,))
    if decisions:
        block = "\n".join(f"- {r['decision']} — {r['justification'][:200]}" for r in decisions)
        parts.append("## قرارات سابقة\n" + block)

    if conversation_id:
        summaries = latest_summaries(db, conversation_id)
        if summaries:
            parts.append("## ملخصات المحادثة (السجل الأصلي محفوظ)\n" +
                         "\n".join(summaries))
        messages = recent_messages(db, conversation_id, recent)
        if messages:
            block = "\n".join(
                f"[{m['role']}] {str(m['content'])[:MESSAGE_CAP]}" for m in messages)
            parts.append("## آخر رسائل المحادثة\n" + block)

    if task_state:
        parts.append("## حالة المهمة الحالية\n" + str(task_state)[:500])

    context = "\n\n".join(parts)
    if len(context) > budget_chars:  # oldest sections drop first; recent messages keep priority
        context = context[-budget_chars:]
    return context


# --------------------------------------------------------------------------- #
# Export / restore
# --------------------------------------------------------------------------- #
MEMORY_TABLES = ("conversations", "messages", "memory_summaries", "agent_memories",
                 "strategic_memories", "task_events", "provider_usage")


def export_memory(db: Database) -> dict[str, Any]:
    data = {"exported_at": _now(), "tables": {}}
    for table in MEMORY_TABLES:
        data["tables"][table] = [dict(r) for r in db.query(f"SELECT * FROM {table}")]
    return data


def restore_memory(db: Database, data: dict[str, Any]) -> dict[str, int]:
    """Restore into this database without duplicating what already exists
    (every table has a stable key: explicit id, content id, or (agent,key))."""
    restored: dict[str, int] = {}
    db.migrate()
    for table in MEMORY_TABLES:
        rows = data.get("tables", {}).get(table, [])
        count = 0
        for row in rows:
            cols = list(row)
            sql = (f"INSERT OR IGNORE INTO {table}({','.join(cols)})"
                   f" VALUES({','.join('?' * len(cols))})")
            count += db.execute(sql, tuple(row[c] for c in cols))
        restored[table] = count
    event("memory.restored", **restored)
    return restored
