from __future__ import annotations

import pytest

from saqr_team.orchestrator.queue import (
    ContentStore,
    TaskQueue,
    already_published,
    dedupe_key,
    record_publish,
)
from saqr_team.orchestrator.runner import HANDLERS, run_batch, run_one
from saqr_team.orchestrator.states import ContentStatus, InvalidTransition, TaskStatus


def test_add_claim_and_complete(db):
    queue = TaskQueue(db)
    task_id = queue.add("health_check", {"x": 1})
    task = queue.claim()
    assert task["id"] == task_id
    assert task["status"] == TaskStatus.RUNNING
    assert task["payload"] == {"x": 1}
    queue.done(task_id, {"ok": True})
    assert queue.get(task_id)["status"] == TaskStatus.DONE
    assert queue.claim() is None


def test_double_claim_is_impossible(db):
    queue = TaskQueue(db)
    queue.add("health_check")
    assert queue.claim() is not None
    # a second runner picking the same queue gets nothing
    assert queue.claim() is None
    assert len(db.query("SELECT * FROM tasks WHERE status='running'")) == 1


def test_checkpoint_survives_failure(db):
    queue = TaskQueue(db)
    task_id = queue.add("health_check")
    queue.claim()
    queue.checkpoint(task_id, {"stage": "drafted", "n": 2})
    status = queue.fail(task_id, "boom")
    assert status is TaskStatus.QUEUED  # retried, not lost
    retried = queue.claim()
    assert retried["checkpoint"]["stage"] == "drafted"
    assert retried["attempts"] == 2


def test_gives_up_after_max_attempts(db):
    queue = TaskQueue(db)
    task_id = queue.add("health_check", max_attempts=2)
    queue.claim()
    assert queue.fail(task_id, "1") is TaskStatus.QUEUED
    queue.claim()
    assert queue.fail(task_id, "2") is TaskStatus.FAILED
    assert queue.get(task_id)["status"] == TaskStatus.FAILED
    assert queue.recent_errors()


def test_requeue_failed_resets_attempts_so_a_fixed_task_runs_again(db):
    queue = TaskQueue(db)
    task_id = queue.add("health_check", max_attempts=1)
    queue.claim()
    queue.fail(task_id, "boom")
    assert queue.requeue_failed(task_id) == 1
    task = queue.claim()
    assert task["id"] == task_id
    assert task["attempts"] == 1  # counter reset - fresh budget after the fix
    # only failed tasks move; done/queued tasks are untouched
    assert queue.requeue_failed("TSK-nope") == 0


def test_unknown_task_type_is_recorded_not_raised(db):
    TaskQueue(db).add("does_not_exist")
    outcome = run_one()
    assert outcome["status"] == "failed"
    assert "no handler" in outcome["error"]


def test_runner_reports_batch(db):
    TaskQueue(db).add("health_check")
    TaskQueue(db).add("health_check")
    summary = run_batch(limit=5)
    assert summary == {"done": 2, "failed": 0, "claimed": 2}


def test_handler_exception_marks_failed_and_logs_error(db):
    def _handler(task, queue):
        raise RuntimeError("intentional")

    HANDLERS["boom"] = _handler
    TaskQueue(db).add("boom")
    outcome = run_one()
    assert outcome["status"] in {"queued", "failed"}
    assert "intentional" in outcome["error"]
    assert db.query("SELECT * FROM errors")


def test_content_requires_core_fields(db):
    store = ContentStore(db)
    with pytest.raises(ValueError, match="missing required fields"):
        store.create(topic="x")


def test_content_lifecycle_and_versioning(db):
    store = ContentStore(db)
    cid = store.create(pillar="P1", topic="n8n", platform="both", format="post",
                      objective="ØªØ¹Ù„ÙŠÙ…ÙŠ", body="v1", hook="h1")
    store.transition(cid, ContentStatus.RESEARCHED)
    store.transition(cid, ContentStatus.PLANNED)
    store.transition(cid, ContentStatus.DRAFTING)
    store.version(cid, "v2", "h2", edited_by="editorial", reason="revise")
    item = store.get(cid)
    assert item["version"] == 2
    versions = db.query("SELECT * FROM content_versions WHERE content_id=?", (cid,))
    assert [v["version"] for v in versions] == [1, 2]
    with pytest.raises(InvalidTransition):
        store.transition(cid, ContentStatus.PUBLISHED)  # cannot skip QC


def test_published_item_cannot_be_republished(db):
    store = ContentStore(db)
    cid = store.create(pillar="P1", topic="x", platform="facebook", format="post", objective="o")
    for status in (ContentStatus.RESEARCHED, ContentStatus.PLANNED, ContentStatus.DRAFTING,
                   ContentStatus.QUALITY_CHECK, ContentStatus.APPROVED,
                   ContentStatus.SCHEDULED, ContentStatus.PUBLISHED):
        store.transition(cid, status)
    with pytest.raises(ValueError, match="already published"):
        store.transition(cid, ContentStatus.SCHEDULED)


def test_duplicate_publish_is_blocked(db):
    key = dedupe_key("facebook", "CNT-1", "2026-11-28 09:00:00")
    assert record_publish(db, "CNT-1", "facebook", "fb_123", "2026-11-28 09:00:00") is True
    assert already_published(db, key) is True
    # same content, same slot, different external id -> still a duplicate
    assert record_publish(db, "CNT-1", "facebook", "fb_999", "2026-11-28 09:00:00") is False
    # a second platform is not a duplicate
    assert record_publish(db, "CNT-1", "instagram", "ig_1", "2026-11-28 09:00:00") is True
    assert len(db.query("SELECT * FROM publish_log")) == 2
