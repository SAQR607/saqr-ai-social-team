from __future__ import annotations

import httpx
import pytest
from pydantic import BaseModel

from saqr_team.llm.router import (
    LLMError,
    LLMRouter,
    NoProviderError,
    Provider,
    ProviderQuotaError,
    ProviderState,
    RateLimitError,
    RequestTooLargeError,
    _extract_json,
    _rate_limit_error,
)

OK_BODY = {
    "choices": [{"message": {"content": '{"title": "مرحبا", "score": 7}'}}]
}


class Sample(BaseModel):
    title: str
    score: int


def _router(handler, *, model: str = "m1", task_models: dict | None = None,
            retry_limit: int = 3) -> LLMRouter:
    client = httpx.Client(transport=httpx.MockTransport(handler), base_url="http://test")
    provider = Provider(name="test", base_url="http://test/v1", api_key="secret-key-12345",
                        model=model, task_models=task_models or {})
    return LLMRouter([provider], client=client, retry_limit=retry_limit)


def test_structured_output_validated():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/chat/completions"
        assert request.headers["authorization"] == "Bearer secret-key-12345"
        return httpx.Response(200, json=OK_BODY)

    result = _router(handler).complete_json(system="s", user="u", schema=Sample)
    assert result.title == "مرحبا"
    assert result.score == 7


def test_invalid_model_output_raises_llm_error():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": "not json at all"}}]})

    router = _router(handler, task_models={"STRUCTURED": "m2"})
    with pytest.raises(LLMError):
        router.complete_json(system="s", user="u", schema=Sample)


def test_invalid_output_retries_then_succeeds():
    """A model answering prose instead of JSON must retry, not kill the task."""
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, json={"choices": [{"message": {"content": "prose, no json"}}]})
        return httpx.Response(200, json=OK_BODY)

    result = _router(handler).complete_json(system="s", user="u", schema=Sample)
    assert result.score == 7
    assert calls["n"] == 2


def test_falls_back_to_second_provider():
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request.headers["authorization"])
        if "first" in request.headers["authorization"]:
            return httpx.Response(401, text="bad key")
        return httpx.Response(200, json=OK_BODY)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    providers = [
        Provider(name="first", base_url="http://test/a", api_key="first-key", model="m"),
        Provider(name="second", base_url="http://test/b", api_key="second-key", model="m"),
    ]
    router = LLMRouter(providers, client=client, retry_limit=2)
    assert router.complete_json(system="s", user="u", schema=Sample).score == 7
    assert len(calls) == 2  # permanent failure did not burn retries


def test_no_provider_is_explicit():
    with pytest.raises(NoProviderError):
        LLMRouter([], client=httpx.Client()).complete_text(system="s", user="u")


def test_retries_are_bounded():
    attempts = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        attempts["n"] += 1
        return httpx.Response(500, text="server error")

    router = _router(handler, retry_limit=3)
    with pytest.raises(LLMError):
        router.complete_text(system="s", user="u")
    assert attempts["n"] == 3


def test_json_mode_fallback_when_unsupported():
    def handler(request: httpx.Request) -> httpx.Response:
        import json as _json

        body = _json.loads(request.content)
        if "response_format" in body:
            return httpx.Response(400, text="response_format not supported")
        return httpx.Response(200, json=OK_BODY)

    assert _router(handler).complete_text(system="s", user="u") is not None


def test_extracts_json_out_of_code_fence():
    assert _extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert _extract_json('noise {"a": 1} trailing') == {"a": 1}
    with pytest.raises(LLMError):
        _extract_json("plain prose")


# --------------------------------------------------------------------------- #
# error classification, 413, schema echo, backoff, durable state
# --------------------------------------------------------------------------- #
def test_413_is_never_retried_unchanged():
    calls = {"n": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        return httpx.Response(413, text="Request too large for model")

    router = _router(handler, retry_limit=3)
    with pytest.raises(RequestTooLargeError):
        router.complete_json(system="s", user="u", schema=Sample)
    assert calls["n"] == 1  # no cooldown-retry of a body that cannot fit


def test_429_tpm_with_free_tier_wording_is_minute_not_daily():
    """Production regression: Groq says 'free tier ... tokens per minute (TPM)'
    and used to be mislabelled as daily (20s cooldown reported as daily quota)."""
    resp = httpx.Response(
        429,
        text='{"error":{"message":"free tier rate limit: tokens per minute (TPM) exceeded"}}',
        headers={"retry-after": "42"},
    )
    err = _rate_limit_error(resp, "GROQ")
    assert not isinstance(err, ProviderQuotaError)
    assert err.limit_type == "tokens"
    assert err.retry_after == 42.0  # official Retry-After is honoured


def test_429_real_groq_body_with_extra_daily_mention_is_still_minute():
    """Real Groq body (production): names TPM for this rejection while the tail
    mentions other limits - minute window must win over 'per day' wording."""
    resp = httpx.Response(
        429,
        text=('rate limit reached for model `openai/gpt-oss-120b` service tier '
              '`on_demand` on tokens per minute (TPM): Limit 8000, Used 5706, '
              'Requested 5706. Reduce your message size. Free plans also have '
              'queries per day limits.'),
        headers={"retry-after": "10"},
    )
    err = _rate_limit_error(resp, "GROQ")
    assert not isinstance(err, ProviderQuotaError)
    assert err.limit_type == "tokens"
    assert err.retry_after == 10.0


def test_429_daily_exhaustion_still_classified_daily():
    resp = httpx.Response(429, json={"errors": [{"message": "Neuron daily limit reached"}]})
    err = _rate_limit_error(resp, "CLOUDFLARE")
    assert isinstance(err, ProviderQuotaError)
    assert err.limit_type == "daily"
    assert err.retry_after > 3600  # waits for the UTC-midnight reset, not 20s


def test_short_window_429_waits_out_the_actual_cooldown_and_retries_same_provider(monkeypatch):
    """Groq TPM 429s carry retry-after of seconds - waiting it out beats
    burning 3x120s on a Cloudflare fallback (production run 47143778850)."""
    calls = {"n": 0}
    sleeps: list[float] = []
    monkeypatch.setattr("saqr_team.llm.router.time.sleep", lambda s: sleeps.append(s))

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(429, text="tokens per minute (TPM) limit reached",
                                  headers={"retry-after": "5"})
        return httpx.Response(200, json=OK_BODY)

    router = _router(handler)
    assert router.complete_json(system="s", user="u", schema=Sample).score == 7
    assert calls["n"] == 2                      # same provider served after the wait
    assert sleeps and 4.0 <= sleeps[0] <= 6.0   # honoured the official retry-after


def test_schema_echo_is_rejected_then_one_repair_succeeds():
    calls = {"n": 0}
    bodies: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        bodies.append(__import__("json").loads(request.content))
        if calls["n"] == 1:
            # exactly what Cloudflare glm-4.7-flash returned in production
            return httpx.Response(200, json={"choices": [{"message": {"content":
                '{"type": "object", "description": "Editorial Agent brief", "properties": {}}}'}}]})
        return httpx.Response(200, json=OK_BODY)

    router = _router(handler)
    assert router.complete_json(system="s", user="u", schema=Sample).score == 7
    assert calls["n"] == 2  # one controlled repair, not an endless loop
    roles = [m["role"] for m in bodies[1]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]  # original input kept
    assert "غير صالحة" in bodies[1]["messages"][-1]["content"]


def test_schema_echo_alone_never_passes_validation():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content":
            '{"type": "object", "description": "x", "properties": {}}}'}}]})

    router = _router(handler, retry_limit=2)
    with pytest.raises(LLMError):
        router.complete_json(system="s", user="u", schema=Sample)


def test_transient_error_backs_off_with_jitter(monkeypatch):
    calls = {"n": 0}
    sleeps: list[float] = []

    def fake_sleep(seconds: float) -> None:
        sleeps.append(seconds)

    def handler(request: httpx.Request) -> httpx.Response:
        calls["n"] += 1
        if calls["n"] == 1:
            raise httpx.ConnectError("connection reset")
        return httpx.Response(200, json=OK_BODY)

    monkeypatch.setattr("saqr_team.llm.router.time.sleep", fake_sleep)
    router = _router(handler)
    assert router.complete_json(system="s", user="u", schema=Sample).score == 7
    assert len(sleeps) == 1 and 0.4 <= sleeps[0] <= 1.6  # 0.5 * 2^0 + jitter(0..0.5)


def test_cooldown_is_durable_across_routers(db):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, text="rate limit exceeded",
                              headers={"retry-after": "120"})

    state = ProviderState()
    router = LLMRouter([Provider(name="test", base_url="http://t/v1", api_key="k",
                                 model="m")],
                       client=httpx.Client(transport=httpx.MockTransport(handler),
                                           base_url="http://t"),
                       retry_limit=1, state=state)
    with pytest.raises(RateLimitError):
        router.complete_json(system="s", user="u", schema=Sample)

    # a brand-new router in a "different run" still sees the cooldown
    fresh = LLMRouter([Provider(name="test", base_url="http://t/v1", api_key="k",
                                model="m")],
                      client=httpx.Client(transport=httpx.MockTransport(handler),
                                          base_url="http://t"),
                      retry_limit=1, state=ProviderState())
    assert fresh.providers[0].cooling()


def test_lease_serializes_concurrent_runs(db):
    state = ProviderState()
    assert state.acquire("GROQ", wait=0) is True
    assert state.acquire("GROQ", wait=0) is False  # another run holds it
    state.release("GROQ")
    assert state.acquire("GROQ", wait=0) is True
