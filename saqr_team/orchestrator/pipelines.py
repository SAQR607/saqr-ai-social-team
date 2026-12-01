"""Task handlers: where the agent organisation actually runs.

Every handler is (payload, queue) -> result, registered by name, so queueing,
retry, resume and failure reporting are inherited from the runner. Each handler
builds its agents fresh, decides nothing itself beyond orchestration, and always
records what it did.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .. import memory
from ..agents import ALL_AGENTS
from ..agents.base import Agent
from ..agents.schemas import ContentBrief
from ..agents.video import VideoAgent
from ..config import config
from ..log import event
from .queue import ContentStore, TaskQueue
from .render import dispatch_render
from .runner import register
from .states import Approval, ContentStatus

# Agent factory - tests replace this with stubs, production builds the real thing.
FACTORY: dict[str, type[Agent]] = dict(ALL_AGENTS)


def agent(name: str, *, db: Any) -> Agent:
    return FACTORY[name](db=db)


def brief_from_item(item: dict[str, Any]) -> ContentBrief:
    """Rebuild the editorial brief from what is stored on the content item."""
    return ContentBrief(
        topic=item.get("topic", ""),
        objective=item.get("objective", ""),
        audience=item.get("audience", ""),
        hook=item.get("hook", ""),
        body=item.get("body", ""),
        visual_spec=item.get("visual_spec", ""),
        references=item.get("source_refs") or [],
    )


def targets_for(item: dict[str, Any]) -> list[str]:
    platform = item.get("platform", "both")
    if platform == "both":
        return ["facebook", "instagram"]
    return [platform]


def start_production(store: ContentStore, queue: TaskQueue, content_id: str,
                     *, needs_video: bool = False) -> None:
    """PLANNED -> DRAFTING and enqueue the platform work (retry-safe: one task per platform)."""
    item = store.get(content_id)
    if not item or item["status"] != ContentStatus.PLANNED:
        return
    if needs_video and item.get("format") in {None, "", "post"}:
        store.db.execute("UPDATE content_items SET format='video' WHERE id=?", (content_id,))
    store.transition(content_id, ContentStatus.DRAFTING, note="production started")
    queue.add("produce", {"content_id": content_id}, content_id=content_id, agent="editorial")


def pending_siblings(db: Any, content_id: str) -> int:
    """Sibling production steps still queued for this item - the gate waits for all of them."""
    row = db.one(
        "SELECT COUNT(*) AS n FROM tasks WHERE content_id=? "
        "AND type IN ('design','render_video') AND status='queued'", (content_id,)
    )
    return int(row["n"] or 0)


def gate_after_production(store: ContentStore, content_id: str) -> dict[str, str]:
    """Move a finished item to QC and then to the approval gate dictated by the mode."""
    item = store.get(content_id)
    if not item:
        return {"status": "missing"}
    status = item["status"]
    if status in {ContentStatus.DRAFTING, ContentStatus.DESIGNING, ContentStatus.VIDEO_PRODUCTION}:
        store.transition(content_id, ContentStatus.QUALITY_CHECK, note="production complete")
        status = ContentStatus.QUALITY_CHECK
    if status == ContentStatus.QUALITY_CHECK:
        if store.db.publish_mode == "A":
            store.transition(content_id, ContentStatus.APPROVED, note="mode A: auto-approved")
            store.set_approval(content_id, Approval.APPROVED)
            return {"gate": "approved"}
        store.transition(content_id, ContentStatus.PENDING_APPROVAL, note="waiting for owner")
        store.set_approval(content_id, Approval.REQUIRED)
        _notify_approval_needed(store.db, item)
        return {"gate": "pending_approval"}
    return {"gate": str(status)}


def _notify_approval_needed(db: Any, item: dict[str, Any]) -> None:
    """The owner must be asked in Telegram - approval silently waiting in a table is useless."""
    chat = config.telegram_owner_chat_id or "unknown"
    text = (
        f"📎 محتوى بانتظار موافقتك\n"
        f"{item['id']} · {item['topic'][:70]}\n"
        f"المنصة: {item['platform']} · العنصر: {item.get('format') or 'post'}\n\n"
        f"اكتب: /approve {item['id']}  أو  /reject {item['id']}\n"
        f"(أو افتح الرسالة وأزرار الموافقة)"
    )
    db.execute(
        "INSERT INTO telegram_replies(chat_id, text, status, sent_at) VALUES(?,?,?,NULL)",
        (chat, text, "pending"),
    )


# --------------------------------------------------------------------------- #
# intelligence
# --------------------------------------------------------------------------- #
@register("trend_scan")
def _trend_scan(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    db = queue.db
    director = agent("executive", db=db)
    allowed, why = director.production_allowed()
    if not allowed:
        return {"skipped": why}

    limit = int(task.get("payload", {}).get("limit", 6))
    results = agent("trend", db=db).scan(assess_limit=limit)
    store, taken = ContentStore(db), 0
    backlog = store.upcoming()

    for item, assessment in results:
        decision = director.evaluate_opportunity(item, assessment, backlog)
        if not decision.take:
            continue
        brief = agent("editorial", db=db).brief(decision, context=item["source_url"])
        content_id = agent("editorial", db=db).persist(brief, decision, store=store)
        start_production(store, queue, content_id, needs_video=decision.needs_video)
        db.execute("UPDATE trends SET status='planned', content_id=? WHERE id=?",
                   (content_id, item.get("id")))
        taken += 1
    event("pipeline.trend_scan", assessed=len(results), taken=taken)
    return {"assessed": len(results), "taken": taken}


@register("daily_plan")
def _daily_plan(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    db = queue.db
    director = agent("executive", db=db)
    allowed, why = director.production_allowed()
    if not allowed:
        return {"skipped": why}

    count = int(task.get("payload", {}).get("count", 3))
    store = ContentStore(db)
    backlog = store.upcoming()
    decisions = director.plan(backlog, count=count)
    planned = 0
    for decision in decisions:
        brief = agent("editorial", db=db).brief(decision)
        content_id = agent("editorial", db=db).persist(brief, decision, store=store)
        start_production(store, queue, content_id, needs_video=decision.needs_video)
        planned += 1
    event("pipeline.daily_plan", planned=planned)
    return {"planned": planned, "topics": [d.topic for d in decisions]}


# --------------------------------------------------------------------------- #
# production
# --------------------------------------------------------------------------- #
@register("produce")
def _produce(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    db = queue.db
    store = ContentStore(db)
    payload = task.get("payload", {})
    content_id = payload.get("content_id") or task.get("content_id")
    item = store.get(content_id)
    if not item:
        raise KeyError(f"content item {content_id!r} not found")

    brief = brief_from_item(item)
    made: list[str] = []
    needs_video = bool(payload.get("needs_video")) or item.get("format") in {"video", "reel"}
    queue.add("design", {"content_id": content_id}, content_id=content_id, agent="creative")
    if needs_video:
        # after design: the state machine only allows DESIGNING -> VIDEO_PRODUCTION
        queue.add("render_video", {"content_id": content_id}, content_id=content_id, agent="video")
    for platform in targets_for(item):
        key = "facebook" if platform == "facebook" else "instagram"
        post = agent(key, db=db).adapt(brief)
        agent(key, db=db).persist(content_id, post, store=store)
        made.append(platform)

    event("pipeline.produce", content_id=content_id, platforms=made, video=needs_video)
    return {"platforms": made, "video": needs_video}


@register("design")
def _design(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    db = queue.db
    store = ContentStore(db)
    payload = task.get("payload", {})
    content_id = payload.get("content_id") or task.get("content_id")
    item = store.get(content_id)
    if not item:
        raise KeyError(f"content item {content_id!r} not found")

    studio = agent("creative", db=db)
    size = "story" if item.get("format") in {"story", "reel"} else "square"
    path = studio.produce(content_id, item["topic"], item.get("visual_spec") or item["body"][:300],
                          pillar=item["pillar"], size=size)
    qc = dict(store.get(content_id).get("qc_json") or {})  # merge: never drop the posts
    qc["graphic"] = str(path)
    db.execute("UPDATE content_items SET qc_json=?, updated_at=datetime('now') WHERE id=?",
               (json.dumps(qc, ensure_ascii=False), content_id))
    if item["status"] == ContentStatus.DRAFTING:
        store.transition(content_id, ContentStatus.DESIGNING, note="graphic rendered")
    if pending_siblings(db, content_id):
        event("pipeline.design", content_id=content_id, gate="waiting")
        return {"graphic": str(path), "gate": "waiting"}
    gate = gate_after_production(store, content_id)
    if gate.get("gate") == "approved":
        queue.add("publish", {"content_id": content_id}, content_id=content_id)
    event("pipeline.design", content_id=content_id, gate=gate.get("gate"))
    return {"graphic": str(path), **gate}


@register("render_video")
def _render_video(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    db = queue.db
    store = ContentStore(db)
    payload = task.get("payload", {})
    content_id = payload.get("content_id") or task.get("content_id")
    item = store.get(content_id)
    if not item:
        raise KeyError(f"content item {content_id!r} not found")

    brief = brief_from_item(item)
    duration = min(int(payload.get("duration_s") or item.get("duration_s") or 60), 90)
    job_path = agent("video", db=db).produce(brief, content_id, max_duration_s=duration)
    status = store.get(content_id)["status"]
    if status == ContentStatus.DRAFTING:  # design has not run yet - walk the legal path
        store.transition(content_id, ContentStatus.DESIGNING, note="video before design")
        status = ContentStatus.DESIGNING
    if status == ContentStatus.DESIGNING:
        store.transition(content_id, ContentStatus.VIDEO_PRODUCTION, note="storyboard written")

    # hand the job to the cloud renderer (GitHub Actions only, never local rendering)
    job = json.loads(Path(job_path).read_text(encoding="utf-8"))
    issues = VideoAgent.validate_job(job)
    if issues:
        raise ValueError(f"video job rejected: {'; '.join(issues)}")
    render = dispatch_render(content_id, job)

    if pending_siblings(db, content_id):
        return {"job": str(job_path), "render": render, "gate": "waiting"}
    gate = gate_after_production(store, content_id)
    if gate.get("gate") == "approved":
        queue.add("publish", {"content_id": content_id}, content_id=content_id)
    event("pipeline.render_video", content_id=content_id, gate=gate.get("gate"),
          dispatched=render.get("dispatched"))
    return {"job": str(job_path), "render": render, **gate}

# --------------------------------------------------------------------------- #
# publishing + measurement
# --------------------------------------------------------------------------- #
@register("publish")
def _publish(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    from ..platforms.publish import PublishError, publish

    db = queue.db
    payload = task.get("payload", {})
    content_id = payload.get("content_id") or task.get("content_id")
    item = ContentStore(db).get(content_id)
    if not item:
        raise KeyError(f"content item {content_id!r} not found")
    platforms = payload.get("platforms") or targets_for(item)

    results: list[dict[str, Any]] = []
    for platform in platforms:
        try:
            results.append(publish(content_id, platform, db=db))
        except PublishError as exc:  # report the refusal instead of retrying forever
            event("publish.refused", content_id=content_id, platform=platform, error=str(exc)[:200])
            results.append({"status": "refused", "platform": platform, "error": str(exc)})
    event("pipeline.publish", content_id=content_id, results=[r["status"] for r in results])
    return {"results": results}


@register("analytics")
def _analytics(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    db = queue.db
    days = int(task.get("payload", {}).get("days", 7))
    analytics = agent("analytics", db=db)
    collected = analytics.collect(days=days)
    findings = analytics.report(days=days)
    decision_id = agent("executive", db=db).evaluate(findings)
    event("pipeline.analytics", stored=collected.get("stored", 0), decision=decision_id)
    return {"collected": collected, "decision_id": decision_id,
            "missing": findings.metrics_missing}


@register("director_message")
def _director_message(task: dict[str, Any], queue: TaskQueue) -> dict[str, Any]:
    """Free text from the owner -> the Executive Director answers, in the record.

    The conversation id is stored in the DB, so it survives provider switches
    (Groq -> Cloudflare) and GitHub Actions restarts untouched.
    """
    db = queue.db
    payload = task.get("payload", {})
    text = str(payload.get("text", "")).strip()
    if not text:
        return {"skipped": "empty message"}

    conv_id = (payload.get("conversation_id")
               or memory.active_conversation(db, kind="director"))
    context = memory.build_context(db, conversation_id=conv_id, agent="executive",
                                   task_state={"task_id": task.get("id"),
                                               "type": task.get("type"),
                                               "attempt": task.get("attempts")})
    # a retried task must not duplicate the owner's message
    last = memory.recent_messages(db, conv_id, 1)
    if not (last and last[-1]["role"] == "user" and last[-1]["content"] == memory.scrub(text)):
        memory.append_message(db, conv_id, "user", text)

    director = agent("executive", db=db)
    answer = director.write(
        "رسالة مباشرة من المالك إليك. أجب بالعربية المصرية، مباشرة وقائمة، بلا مبالغة.\n"
        + (f"سياق المحادثة والذاكرة (مستخرج من قاعدة البيانات، السجل الأصلي محفوظ):\n{context}\n\n"
           if context else "")
        + f"الرسالة الحالية: {text}\n"
        "إن طلب المالك أمراً يتجاوز صلاحياتك (حذف، شراء، تغيير اعتمادات) فارفض بلباقة واشرح السبب.",
        task="WRITE_AR",
        temperature=0.5,
    )
    router = getattr(director, "router", None)  # stubs in tests have no router
    memory.append_message(db, conv_id, "assistant", answer,
                          provider=getattr(router, "last_provider", None),
                          model=getattr(router, "last_model", None))
    decision_id = director.record(f"رد على رسالة المالك: {text[:120]}", answer[:2000])
    db.execute(
        "INSERT INTO telegram_replies(chat_id, text, status, sent_at) VALUES(?,?,?,NULL)",
        (config.telegram_owner_chat_id or "unknown", answer, "pending"),
    )
    return {"decision_id": decision_id, "reply_len": len(answer),
            "conversation_id": conv_id}


def brief_to_json(brief: ContentBrief) -> str:
    return json.dumps(brief.model_dump(), ensure_ascii=False)


__all__ = ["FACTORY", "agent", "brief_from_item", "targets_for", "start_production"]
