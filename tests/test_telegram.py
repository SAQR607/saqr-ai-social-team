from __future__ import annotations

import pytest

from saqr_team.bot import commands
from saqr_team.bot.commands import Reply, handle
from saqr_team.bot.handler import run
from saqr_team.orchestrator.queue import ContentStore, TaskQueue
from saqr_team.orchestrator.states import ContentStatus

OWNER = "111222333"
STRANGER = "999888777"


@pytest.fixture()
def owner(db, monkeypatch):
    monkeypatch.setattr(commands.config, "telegram_owner_chat_id", OWNER)
    return db


def msg(text: str, chat_id: str = OWNER, update_id: int = 1) -> dict:
    return {"update_id": update_id, "message": {"chat": {"id": chat_id}, "text": text,
                                                "from": {"id": chat_id}}}


def test_unauthorised_chat_gets_no_data(owner):
    reply = handle(msg("/status", chat_id=STRANGER))[0]
    assert reply.text == commands.UNAUTHORISED


def test_authorised_status(owner):
    replies = handle(msg("/status"))
    assert len(replies) == 1
    assert "حالة المنظمة" in replies[0].text
    assert "وضع النشر" in replies[0].text


def test_mode_switch_persists(owner):
    assert "تم تغيير" in handle(msg("/mode B"))[0].text
    assert owner.publish_mode == "B"
    # bad value is rejected, mode unchanged
    assert "A أو B أو C" in handle(msg("/mode Z"))[0].text
    assert owner.publish_mode == "B"
    # no argument shows the switcher buttons
    assert handle(msg("/mode"))[0].buttons


def test_pause_and_resume(owner):
    assert handle(msg("/pause"))[0].text.startswith("⏸")
    assert owner.paused is True
    assert handle(msg("/resume"))[0].text.startswith("▶️")
    assert owner.paused is False


def test_calendar_reports_empty_honestly(owner):
    assert "لا توجد عناصر" in handle(msg("/calendar"))[0].text


def test_calendar_lists_and_pages(owner):
    store = ContentStore(owner)
    for i in range(8):
        store.create(pillar="P1", topic=f"موضوع {i}", platform="both", format="post",
                     objective="تعليمي", status=ContentStatus.PLANNED)
    reply = handle(msg("/calendar"))[0]
    assert "CNT-" in reply.text
    assert any("التالي" in label for row in reply.buttons for label, _ in row)
    page2 = handle(msg("/calendar 1"))[0]
    assert page2 != reply.text


def test_callback_view_then_approve(owner):
    store = ContentStore(owner)
    cid = store.create(pillar="P1", topic="n8n", platform="facebook", format="post", objective="o")
    store.transition(cid, ContentStatus.RESEARCHED)
    store.transition(cid, ContentStatus.PLANNED)
    store.transition(cid, ContentStatus.DRAFTING)
    store.transition(cid, ContentStatus.QUALITY_CHECK)
    store.transition(cid, ContentStatus.PENDING_APPROVAL)

    view = handle({"update_id": 5, "callback_query": {"id": "1", "data": f"view:{cid}",
                                                      "message": {"chat": {"id": OWNER}}}})[0]
    assert "n8n" in view.text
    assert any("موافقة" in label for row in view.buttons for label, _ in row)

    approved = handle({"update_id": 6, "callback_query": {"id": "2", "data": f"approve:{cid}",
                                                          "message": {"chat": {"id": OWNER}}}})[0]
    assert "تمت الموافقة" in approved.text
    assert owner.one("SELECT approval FROM content_items WHERE id=?", (cid,))["approval"] == "approved"
    # approval must TRIGGER publishing - an approved item that never publishes is a dead end
    queued = owner.query("SELECT type, payload_json FROM tasks WHERE content_id=? AND status='queued'",
                         (cid,))
    assert any(q["type"] == "publish" for q in queued)


def test_approval_gate_notifies_the_owner_in_telegram(owner, monkeypatch):
    from saqr_team.orchestrator import pipelines
    from saqr_team.orchestrator.pipelines import gate_after_production

    monkeypatch.setattr(pipelines.config, "telegram_owner_chat_id", OWNER)
    store = ContentStore(owner)
    cid = store.create(pillar="P1", topic="شرح Python", platform="both", format="post", objective="o")
    for status in (ContentStatus.RESEARCHED, ContentStatus.PLANNED, ContentStatus.DRAFTING,
                   ContentStatus.QUALITY_CHECK):
        store.transition(cid, status, note="walk")

    gate = gate_after_production(store, cid)
    assert gate["gate"] == "pending_approval"
    row = owner.one("SELECT chat_id, text, status FROM telegram_replies ORDER BY id DESC")
    assert row["chat_id"] == OWNER and row["status"] == "pending"
    assert f"/approve {cid}" in row["text"]
    # a second gate call (task retry) must not spam the owner again
    before = owner.one("SELECT COUNT(*) AS n FROM telegram_replies")["n"]
    gate_after_production(store, cid)
    assert owner.one("SELECT COUNT(*) AS n FROM telegram_replies")["n"] == before


def test_mode_a_auto_approve_gate_reports_approved(owner):
    from saqr_team.orchestrator.pipelines import gate_after_production

    owner.set_setting("publish_mode", "A")
    store = ContentStore(owner)
    cid = store.create(pillar="P1", topic="x", platform="facebook", format="post", objective="o")
    for status in (ContentStatus.RESEARCHED, ContentStatus.PLANNED, ContentStatus.DRAFTING,
                   ContentStatus.QUALITY_CHECK):
        store.transition(cid, status, note="walk")
    assert gate_after_production(store, cid)["gate"] == "approved"
    assert store.get(cid)["status"] == ContentStatus.APPROVED


def test_flush_pending_is_safe_without_token_or_rows(owner):
    from saqr_team.bot.telegram import flush_pending

    assert flush_pending(db=owner) == {"pending": 0, "sent": 0}
    owner.execute(
        "INSERT INTO telegram_replies(chat_id, text, status, sent_at) VALUES(?,?,?,NULL)",
        ("123", "أجوبة", "pending"),
    )
    # tests have no bot token: the row must stay pending (never marked sent, never lost)
    result = flush_pending(db=owner, token="")
    assert result == {"pending": 1, "sent": 0}
    assert owner.one("SELECT status FROM telegram_replies")["status"] == "pending"


def test_poll_once_reads_updates_and_advances_the_offset(owner, monkeypatch):
    """Inbound without a webhook: updates flow through the real handler once."""
    import httpx

    import saqr_team.bot.telegram as tg
    from saqr_team.cli import _poll_once

    monkeypatch.setattr(commands.config, "telegram_token", "123456:TEST-TOKEN-VALUE")
    monkeypatch.setattr(commands.config, "telegram_owner_chat_id", OWNER)
    monkeypatch.setattr(tg, "send", lambda chat, replies, token=None: len(replies))
    owner.set_setting("telegram_offset", "5")

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("getWebhookInfo"):
            return httpx.Response(200, json={"ok": True, "result": {"url": ""}})
        assert "offset=5" in str(request.url)  # the stored high-water mark is sent back
        return httpx.Response(200, json={
            "ok": True,
            "result": [{"update_id": 5, "message": {"chat": {"id": OWNER},
                                                    "text": "/status",
                                                    "from": {"id": OWNER}}}],
        })

    http = httpx.Client(transport=httpx.MockTransport(handler))
    result = _poll_once(http, owner, "123456:TEST-TOKEN-VALUE")
    assert result["status"] == "ok" and result["received"] == 1
    assert owner.get_setting("telegram_offset") == "6"          # crash-safe high-water mark
    row = owner.one("SELECT status, text FROM telegram_commands WHERE update_id=5")
    assert row and row["text"] == "/status"                      # executed exactly once
    # second poll with the advanced offset returns nothing new
    http2 = httpx.Client(transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"ok": True, "result": []})))
    assert _poll_once(http2, owner, "123456:TEST-TOKEN-VALUE")["received"] == 0


def test_poll_once_defers_to_an_active_webhook(owner, monkeypatch):
    import httpx

    from saqr_team.cli import _poll_once

    monkeypatch.setattr(commands.config, "telegram_token", "123456:TEST-TOKEN-VALUE")

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "ok": True, "result": {"url": "https://gw.example.workers.dev/"}})

    http = httpx.Client(transport=httpx.MockTransport(handler))
    result = _poll_once(http, owner, "123456:TEST-TOKEN-VALUE")
    assert result["status"] == "webhook_active"  # getUpdates is never called (409 guard)


def test_illegal_approval_is_refused_not_crashed(owner):
    cid = ContentStore(owner).create(pillar="P1", topic="x", platform="facebook",
                                     format="post", objective="o")
    reply = handle(msg(f"/approve {cid}"))[0]  # still in IDEA -> illegal
    assert reply.text.startswith("⚠️")


def test_free_text_is_queued_for_the_executive(owner):
    reply = handle(msg("عايز حملة عن AI Agents بكرة"))[0]
    assert reply.enqueue and reply.enqueue[0][0] == "director_message"


def test_unregistered_director_task_never_crashes_the_run(owner):
    run(msg("مرحبا"), db=owner, sender=lambda chat, replies: 1)
    queued = TaskQueue(owner).active()
    assert queued and queued[0]["type"] == "director_message"
    # executing it parks the task as failed instead of raising
    from saqr_team.orchestrator.runner import run_one

    outcome = run_one(db=owner)
    assert outcome["status"] in {"queued", "failed"}
    # the handler now exists; without an LLM key it parks with a clear reason
    assert any(token in outcome["error"] for token in ("no handler", "no LLM provider"))
    assert TaskQueue(owner).active() or TaskQueue(owner).recent_errors()


def test_run_deduplicates_on_update_id(owner):
    sent = []
    payload = {"update": msg("/status", update_id=42)}
    first = run(payload, db=owner, sender=lambda chat, replies: sent.append(chat) or 1)
    second = run(payload, db=owner, sender=lambda chat, replies: sent.append(chat) or 1)
    assert first["status"] == "done"
    assert second["status"] == "duplicate"
    assert len(sent) == 1  # the owner is never spammed twice for one update


def test_run_records_the_command(owner):
    run({"update": msg("/report", update_id=77)}, db=owner, sender=lambda c, r: 1)
    row = owner.one("SELECT status, text FROM telegram_commands WHERE update_id=77")
    assert row["status"] == "done"
    assert row["text"] == "/report"


def test_reply_dataclass_defaults():
    reply = Reply("hello")
    assert reply.buttons == [] and reply.enqueue == []
