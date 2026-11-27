"""Minimal multi-provider LLM router.

Deliberately not a framework: providers are OpenAI-compatible HTTP endpoints,
outputs are validated with pydantic, and failure walks the provider list.
No provider, no task. Bounded retries only - never an infinite loop.
"""

from __future__ import annotations

import json
import re
from typing import Any, Callable, Iterable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ..config import config
from ..log import event, register_secret

T = TypeVar("T", bound=BaseModel)

_FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```$", re.MULTILINE)


class LLMError(RuntimeError):
    """All retries/providers exhausted. Task state is preserved by the caller."""


class NoProviderError(LLMError):
    pass


class Provider(BaseModel):
    name: str
    base_url: str
    api_key: str
    model: str
    task_models: dict[str, str] = {}

    def model_for(self, task: str) -> str:
        return self.task_models.get(task.upper(), self.model)


def providers_from_env() -> list[Provider]:
    out: list[Provider] = []
    for name in config.llm_providers:
        cfg = config.provider_cfg(name)
        if not cfg:
            continue
        task_models = {
            task: model
            for task in ("PLAN", "RESEARCH", "WRITE_AR", "SCRIPT", "CLASSIFY", "QC", "STRUCTURED")
            if (model := config.task_model(name, task))
        }
        provider = Provider(**cfg, task_models=task_models)
        register_secret(provider.api_key)
        out.append(provider)
    return out


def _extract_json(text: str) -> dict[str, Any]:
    cleaned = _FENCE.sub("", text.strip()).strip()
    try:
        value = json.loads(cleaned)
    except json.JSONDecodeError:
        start, end = cleaned.find("{"), cleaned.rfind("}")
        if start < 0 or end <= start:
            raise LLMError("model returned no JSON object") from None
        value = json.loads(cleaned[start : end + 1])
    if not isinstance(value, dict):
        raise LLMError("model returned a JSON value that is not an object")
    return value


class LLMRouter:
    def __init__(
        self,
        providers: Iterable[Provider] | None = None,
        *,
        client: httpx.Client | None = None,
        retry_limit: int | None = None,
    ) -> None:
        self.providers = list(providers if providers is not None else providers_from_env())
        self._client = client or httpx.Client(timeout=60.0)
        self.retry_limit = retry_limit if retry_limit is not None else config.llm_retry_limit

    # -- public API ---------------------------------------------------------
    def complete_json(
        self,
        *,
        system: str,
        user: str,
        schema: type[T],
        task: str = "STRUCTURED",
        temperature: float = 0.4,
    ) -> T:
        payload = self._complete(
            system=system,
            user=user,
            task=task,
            temperature=temperature,
            want_json=True,
        )
        try:
            return schema.model_validate(_extract_json(payload))
        except (ValidationError, LLMError, json.JSONDecodeError) as exc:
            raise LLMError(f"structured output failed validation: {exc}") from exc

    def complete_text(
        self, *, system: str, user: str, task: str = "WRITE_AR", temperature: float = 0.7
    ) -> str:
        return self._complete(system=system, user=user, task=task, temperature=temperature,
                              want_json=False).strip()

    # -- internals ----------------------------------------------------------
    def _complete(
        self, *, system: str, user: str, task: str, temperature: float, want_json: bool
    ) -> str:
        if not self.providers:
            raise NoProviderError(
                "no LLM provider configured - set LLM_PROVIDERS and LLM_<NAME>_API_KEY "
                "(GitHub Secrets in production)"
            )
        failures: list[str] = []
        for provider in self.providers:
            messages = [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ]
            for attempt in range(1, self.retry_limit + 1):
                try:
                    content = self._request(provider, messages, task, temperature, want_json)
                except (httpx.HTTPError, LLMError) as exc:
                    failures.append(f"{provider.name}#{attempt}: {exc}")
                    event("llm.provider_error", provider=provider.name, task=task, attempt=attempt,
                          error=str(exc)[:300])
                    if _is_permanent(exc):
                        break  # bad key/quota -> do not burn the retry budget
                    continue
                if content:
                    event("llm.ok", provider=provider.name, task=task, attempt=attempt)
                    return content
                failures.append(f"{provider.name}#{attempt}: empty response")
        raise LLMError(
            f"all providers failed for task={task} after "
            f"{len(failures)} attempts: " + " | ".join(failures[:6])
        )

    def _request(
        self,
        provider: Provider,
        messages: list[dict[str, str]],
        task: str,
        temperature: float,
        want_json: bool,
    ) -> str:
        body: dict[str, Any] = {
            "model": provider.model_for(task),
            "messages": messages,
            "temperature": temperature,
        }
        if want_json:
            body["response_format"] = {"type": "json_object"}
        resp = self._client.post(
            f"{provider.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {provider.api_key}"},
            json=body,
        )
        if resp.status_code in (400, 404, 422) and want_json:
            body.pop("response_format", None)  # provider does not support json mode
            resp = self._client.post(
                f"{provider.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {provider.api_key}"},
                json=body,
            )
        if resp.status_code >= 400:
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:400]}")
        try:
            data = resp.json()
            return (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise LLMError(f"unexpected response shape: {exc}") from exc


def _is_permanent(exc: BaseException) -> bool:
    text = str(exc)
    return any(code in text for code in ("401", "403", "quota", "QUOTA", "insufficient_quota"))


def build_router() -> LLMRouter:
    """Factory used by agents and by the CLI."""
    return LLMRouter()


# Type alias so agents can annotate their dependency without importing httpx.
RouterFactory = Callable[[], LLMRouter]
