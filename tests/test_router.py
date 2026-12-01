from __future__ import annotations

import httpx
import pytest
from pydantic import BaseModel

from saqr_team.llm.router import LLMError, LLMRouter, NoProviderError, Provider, _extract_json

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
