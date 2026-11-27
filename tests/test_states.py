from __future__ import annotations

import pytest

from saqr_team.orchestrator.states import (
    ContentStatus,
    InvalidTransition,
    TaskStatus,
    assert_transition,
    next_queue_status,
)


def test_happy_path_is_legal():
    path = [
        ContentStatus.IDEA, ContentStatus.RESEARCHED, ContentStatus.PLANNED,
        ContentStatus.DRAFTING, ContentStatus.DESIGNING, ContentStatus.QUALITY_CHECK,
        ContentStatus.APPROVED, ContentStatus.SCHEDULED, ContentStatus.PUBLISHED,
        ContentStatus.ANALYZED,
    ]
    for cur, nxt in zip(path, path[1:], strict=False):
        assert assert_transition(cur, nxt) is nxt


def test_cannot_skip_quality_check():
    with pytest.raises(InvalidTransition):
        assert_transition(ContentStatus.DRAFTING, ContentStatus.PUBLISHED)


def test_cannot_publish_twice():
    with pytest.raises(InvalidTransition):
        assert_transition(ContentStatus.PUBLISHED, ContentStatus.SCHEDULED)


def test_rejected_goes_back_to_planning():
    assert assert_transition(ContentStatus.REJECTED, ContentStatus.PLANNED)


def test_archived_is_terminal():
    for target in ContentStatus:
        if target is ContentStatus.ARCHIVED:
            continue
        with pytest.raises(InvalidTransition):
            assert_transition(ContentStatus.ARCHIVED, target)


def test_task_claim_only_from_queued():
    assert next_queue_status(TaskStatus.QUEUED) is TaskStatus.RUNNING
    with pytest.raises(InvalidTransition):
        next_queue_status(TaskStatus.DONE)
