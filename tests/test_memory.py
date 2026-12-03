"""Priority 4: persistent AI memory + Groq/Cloudflare provider behaviour.

Every persistence test runs against the REAL isolated on-disk database (the `db`
fixture) - memory is never mocked when we are testing memory. LLM calls are
mocked transports; no real credentials exist in this suite.
"""

from __future__ import annotations

import json
import time
from datetime import timedelta

import httpx

from saqr_team import memory
from saqr_team.llm.router import (
    LLMRouter,
    Provider,
    ProviderQuotaError,
    RateLimitError,
)

OK_BODY = {"choices": [{"message": {"content": "ok"}}]}


# --------------------------------------------------------------------------- #
# Conversation memory
# --------------------------------------------------------------------------- #
def test_messages_persist_and_read_back_chronologically(db):
    conv = memory.active_conversation(db)
    memory.append_message(db, conv, "user", "أول رسالة")
    memory.append_message(db, conv, "assistant", "رد", provider="groq", model="m1")

    rows = memory.recent_messages(db, conv)
    assert [r["role"] for r in rows] == ["user", "assistant"]
    assert rows[1]["provider"] == "groq"
    assert memory.count_messages(db, conv) == 2


def test_provider_switch_keeps_the_same_conversation_id(db):
    conv = memory.active_conversation(db)
    memory.append_message(db, conv, "user", "قبل التبديل")
    # switching providers (or restarting the workflow) never mints a new id
    assert memory.active_conversation(db) == conv
    assert memory.active_conversation(db, kind="director") == conv


def test_secrets_are_scrubbed_before_reaching_the_database(db):
    from saqr_team.log import register_secret

    register_secret("gsk_real_secret_value_123")
    conv = memory.active_conversation(db)
    memory.append_message(db, conv, "user", "key is gsk_real_secret_value_123")
    stored = memory.recent_messages(db, conv)[0]["content"]
    assert "gsk_real_secret_value_123" not in stored
    assert "***" in stored


def test_summaries_are_additive_originals_never_deleted(db):
    conv = memory.active_conversation(db)
    for i in range(5):
        memory.append_message(db, conv, "user", f"رسالة {i}")
    memory.add_summary(db, "ملخص: ناقشنا خطة الأسبوع", conversation_id=conv)

    assert memory.count_messages(db, conv) == 5  # originals untouched
    assert any("ملخص" in s for s in memory.latest_summaries(db, conv))


# --------------------------------------------------------------------------- #
# Context builder - a slice, never the archive
# --------------------------------------------------------------------------- #
def test_build_context_is_bounded_and_keeps_recent_messages(db):
    conv = memory.active_conversation(db)
    for i in range(80):
        memory.append_message(db, conv, "user", f"رسالة قديمة {i} " + "x" * 100)
    memory.append_message(db, conv, "user", "الرسالة الأحدث")

    small = memory.build_context(db, conversation_id=conv, budget_chars=2000)
    assert len(small) <= 2000
    assert "الرسالة الأحدث" in small  # newest content wins the budget
    assert "رسالة قديمة 0" not in small  # the archive is not dumped


def test_build_context_includes_strategic_and_agent_memory(db):
    memory.strategic_set(db, "objective", "نمو الوصول غير المدفوع", source="test")
    memory.remember(db, "executive", "style", "مباشر")
    conv = memory.active_conversation(db)

    ctx = memory.build_context(db, conversation_id=conv, agent="executive")
    assert "objective" in ctx and "مباشر" in ctx
    # another agent's private memory never leaks into this one
    assert "style" not in memory.build_context(db, agent="planner")


def test_strategic_memory_seeds_from_brand_and_visual_docs(db):
    memory.ensure_strategic_seed(db)
    keys = set(memory.strategic_all(db))
    assert "brand_profile" in keys
    assert "visual_identity" in keys  # docs/BRAND_VISUAL_IDENTITY.md content
    # re-running the seed never duplicates or overwrites curated rows
    memory.strategic_set(db, "brand_profile", "edited-by-human", source="human")
    memory.ensure_strategic_seed(db)
    assert memory.strategic_all(db)["brand_profile"] == "edited-by-human"


def test_strategic_seed_survives_uppercase_declared_key(db):
    """Production Turso declares the column as `KEY`; SQLite preserves the
    declared case in cursor description, so reads must not KeyError."""
    db.execute("DROP TABLE IF EXISTS strategic_memories")
    db.execute(
        'CREATE TABLE strategic_memories (KEY TEXT PRIMARY KEY, '
        'value_json TEXT NOT NULL DEFAULT "{}", source TEXT NOT NULL DEFAULT "", '
        'updated_at TEXT NOT NULL DEFAULT (datetime(\'now\')))'
    )
    memory.ensure_strategic_seed(db)  # must not raise KeyError: 'key'
    assert "brand_profile" in memory.strategic_all(db)


def test_agent_memory_isolation(db):
    memory.remember(db, "executive", "decision_style", "concise")
    assert memory.recall(db, "executive") == {"decision_style": "concise"}
    assert memory.recall(db, "trend") == {}          # no leakage
    memory.remember(db, "executive", "decision_style", "warmer")  # upsert, not dup
    assert len(memory.recall(db, "executive")) == 1


# --------------------------------------------------------------------------- #
# Task history + export/restore
# --------------------------------------------------------------------------- #
def test_task_events_are_an_append_only_trail(db):
    memory.record_task_event(db, "TSK-1", "claimed", {"attempt": 1})
    memory.record_task_event(db, "TSK-1", "error", {"error": "429"})
    memory.record_task_event(db, "TSK-1", "claimed", {"attempt": 2})
    trail = memory.task_events(db, "TSK-1")
    assert [e["event"] for e in trail] == ["claimed", "error", "claimed"]
    assert memory.task_events(db, "TSK-OTHER") == []


def test_export_restore_roundtrip_is_idempotent(db):
    conv = memory.active_conversation(db)
    memory.append_message(db, conv, "user", "محادثة مهمة")
    memory.remember(db, "executive", "k", {"nested": True})
    memory.record_usage(db, "groq", "m1", prompt_tokens=10, completion_tokens=5)

    data = memory.export_memory(db)
    assert data["tables"]["messages"][0]["content"] == "محادثة مهمة"

    first = memory.restore_memory(db, data)    # same DB -> nothing duplicated
    second = memory.restore_memory(db, data)
    assert sum(first.values()) == 0
    assert memory.count_messages(db, conv) == 1
    assert second == first

    # export contains memory only, never credentials
    blob = json.dumps(data, ensure_ascii=False)
    assert "api_key" not in blob and "API_TOKEN" not in blob


def test_usage_report_counts_requests_and_rate_limits(db):
    memory.record_usage(db, "groq", "m1", prompt_tokens=100, completion_tokens=20)
    memory.record_usage(db, "groq", "m1", rate_limited=True)
    memory.record_usage(db, "cloudflare", "m2", prompt_tokens=7)
    rows = {r["provider"]: r for r in memory.usage_report(db, days=1)}
    assert rows["groq"]["requests"] == 2
    assert rows["groq"]["rate_limited"] == 1
    assert rows["groq"]["prompt_tokens"] == 100
    assert rows["cloudflare"]["requests"] == 1


# --------------------------------------------------------------------------- #
# Router: rate limits, cooldowns, provider order
# --------------------------------------------------------------------------- #
def _two_providers(handler, retry_limit: int = 2) -> LLMRouter:
    client = httpx.Client(transport=httpx.MockTransport(handler))
    return LLMRouter(
        [
            Provider(name="groq", base_url="http://a/v1", api_key="k1", model="m1"),
            Provider(name="cloudflare", base_url="http://b/v1", api_key="k2", model="m2"),
        ],
        client=client,
        retry_limit=retry_limit,
    )


def test_429_cools_that_provider_and_the_next_one_serves_the_request():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        calls.append(host)
        if host == "a":
            return httpx.Response(429, text="rate limit exceeded",
                                  headers={"retry-after": "120"})
        return httpx.Response(200, json=OK_BODY)

    router = _two_providers(handler)
    assert router.complete_text(system="s", user="u") == "ok"
    assert calls == ["a", "b"]                     # no retry hammering after 429
    assert router.providers[0].cooling()           # groq is on cooldown
    assert not router.providers[1].cooling()

    # second request: cooling provider is skipped entirely
    assert router.complete_text(system="s", user="u") == "ok"
    assert calls == ["a", "b", "b"]


def test_all_providers_limited_raises_ratelimiterror_so_the_task_stays_queued():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="too many requests")

    router = _two_providers(handler, retry_limit=1)
    try:
        router.complete_text(system="s", user="u")
    except RateLimitError as exc:
        assert "stays queued" in str(exc)
    else:
        raise AssertionError("RateLimitError expected (task must not be failed)")


def test_cloudflare_daily_quota_cools_until_the_free_reset():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"errors": [{"message": "Neuron daily limit reached"}]})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    cf = Provider(name="cloudflare", base_url="http://b/v1", api_key="k", model="m")
    router = LLMRouter([cf], client=client, retry_limit=1)

    try:
        router.complete_text(system="s", user="u")
    except RateLimitError as exc:
        assert isinstance(exc, ProviderQuotaError)
        assert exc.limit_type == "daily"
        # cooldown reaches the 00:00 UTC reset, not a few seconds
        assert cf.cooldown_until - time.time() > 3600
    else:
        raise AssertionError("ProviderQuotaError expected")


def test_usage_is_recorded_on_success_and_on_rate_limit(db, monkeypatch):
    from saqr_team.memory import usage_report

    def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={
            "choices": [{"message": {"content": "ok"}}],
            "usage": {"prompt_tokens": 11, "completion_tokens": 3},
        })

    client = httpx.Client(transport=httpx.MockTransport(ok_handler))
    router = LLMRouter(
        [Provider(name="groq", base_url="http://a/v1", api_key="k", model="m1")],
        client=client,
        usage_recorder=lambda name, model, **f: memory.record_usage(db, name, model, **f),
    )
    router.complete_text(system="s", user="u")
    assert router.last_provider == "groq" and router.last_model == "m1"
    rows = usage_report(db, days=1)
    assert rows[0]["prompt_tokens"] == 11

    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="rate limited")

    # short-window 429s are now waited out in-place - skip the real sleeps here
    monkeypatch.setattr("saqr_team.llm.router.time.sleep", lambda s: None)
    router._client = httpx.Client(transport=httpx.MockTransport(limited))
    try:
        router.complete_text(system="s", user="u")
    except RateLimitError:
        pass
    assert usage_report(db, days=1)[0]["rate_limited"] >= 1


def test_cooldown_recovers_so_a_provider_is_reused_after_the_window(db):
    def limited(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="rate limit")

    client = httpx.Client(transport=httpx.MockTransport(limited))
    provider = Provider(name="groq", base_url="http://a/v1", api_key="k", model="m")
    router = LLMRouter([provider], client=client, retry_limit=1)
    try:
        router.complete_text(system="s", user="u")
    except RateLimitError:
        pass
    provider.cooldown_until = time.time() - 1  # window elapsed
    provider.name = "groq"
    assert not provider.cooling()


# --------------------------------------------------------------------------- #
# Queue: stale-run recovery (same clock as claim/heartbeat)
# --------------------------------------------------------------------------- #
def test_stale_running_tasks_are_requeued_but_fresh_ones_are_not(db):
    from saqr_team.orchestrator.queue import TaskQueue

    q = TaskQueue(db)
    stale_id = q.add("director_message", {"text": "stale"})
    fresh_id = q.add("director_message", {"text": "fresh"})

    from saqr_team.config import config
    now = config.now()
    for tid, age_min in ((stale_id, 90), (fresh_id, 5)):
        db.execute("UPDATE tasks SET status='running', updated_at=? WHERE id=?",
                   ((now - timedelta(minutes=age_min)).strftime("%Y-%m-%d %H:%M:%S"), tid))

    assert q.requeue_stale(minutes=60) == 1
    assert db.one("SELECT status FROM tasks WHERE id=?", (stale_id,))["status"] == "queued"
    assert db.one("SELECT status FROM tasks WHERE id=?", (fresh_id,))["status"] == "running"
