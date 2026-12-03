"""Content lifecycle state machine. Transitions are enforced - no agent can skip QC."""

from __future__ import annotations

from enum import StrEnum


class ContentStatus(StrEnum):
    IDEA = "IDEA"
    RESEARCHED = "RESEARCHED"
    PLANNED = "PLANNED"
    DRAFTING = "DRAFTING"
    DESIGNING = "DESIGNING"
    VIDEO_PRODUCTION = "VIDEO_PRODUCTION"
    QUALITY_CHECK = "QUALITY_CHECK"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    APPROVED = "APPROVED"
    SCHEDULED = "SCHEDULED"
    PUBLISHED = "PUBLISHED"
    ANALYZED = "ANALYZED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    ARCHIVED = "ARCHIVED"


class TaskStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"
    DEFERRED = "deferred"  # waiting for provider capacity - not a task defect


class Approval(StrEnum):
    NONE = "none"
    REQUIRED = "required"
    APPROVED = "approved"
    REJECTED = "rejected"
    REVISION = "revision"


# Legal moves only. Anything else raises InvalidTransition.
TRANSITIONS: dict[ContentStatus, set[ContentStatus]] = {
    ContentStatus.IDEA: {ContentStatus.RESEARCHED, ContentStatus.ARCHIVED, ContentStatus.FAILED},
    ContentStatus.RESEARCHED: {ContentStatus.PLANNED, ContentStatus.ARCHIVED, ContentStatus.FAILED},
    ContentStatus.PLANNED: {ContentStatus.DRAFTING, ContentStatus.ARCHIVED, ContentStatus.FAILED},
    ContentStatus.DRAFTING: {ContentStatus.DESIGNING, ContentStatus.QUALITY_CHECK, ContentStatus.FAILED},
    ContentStatus.DESIGNING: {
        ContentStatus.VIDEO_PRODUCTION,
        ContentStatus.QUALITY_CHECK,
        ContentStatus.FAILED,
    },
    ContentStatus.VIDEO_PRODUCTION: {ContentStatus.QUALITY_CHECK, ContentStatus.FAILED},
    ContentStatus.QUALITY_CHECK: {
        ContentStatus.PENDING_APPROVAL,
        ContentStatus.APPROVED,
        ContentStatus.REJECTED,
        ContentStatus.FAILED,
    },
    ContentStatus.PENDING_APPROVAL: {
        ContentStatus.APPROVED,
        ContentStatus.REJECTED,
        ContentStatus.PLANNED,  # revision request -> back to planning
    },
    ContentStatus.REJECTED: {ContentStatus.PLANNED, ContentStatus.ARCHIVED},
    ContentStatus.APPROVED: {ContentStatus.SCHEDULED, ContentStatus.FAILED},
    ContentStatus.SCHEDULED: {ContentStatus.PUBLISHED, ContentStatus.FAILED},
    ContentStatus.PUBLISHED: {ContentStatus.ANALYZED, ContentStatus.FAILED},
    ContentStatus.ANALYZED: {ContentStatus.ARCHIVED},
    ContentStatus.FAILED: {ContentStatus.PLANNED, ContentStatus.ARCHIVED},
    ContentStatus.ARCHIVED: set(),
}

# Statuses from which nothing may be published twice.
TERMINAL_PUBLISH = {ContentStatus.PUBLISHED, ContentStatus.ANALYZED}


class InvalidTransition(ValueError):
    pass


def assert_transition(current: ContentStatus | str, target: ContentStatus | str) -> ContentStatus:
    cur = ContentStatus(current)
    tgt = ContentStatus(target)
    if tgt not in TRANSITIONS.get(cur, set()):
        raise InvalidTransition(f"{cur} -> {tgt} is not a legal transition")
    return tgt


def next_queue_status(cur: TaskStatus) -> TaskStatus:
    if cur is TaskStatus.QUEUED:
        return TaskStatus.RUNNING
    raise InvalidTransition(f"cannot claim a {cur} task")
