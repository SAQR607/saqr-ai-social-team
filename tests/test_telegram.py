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
