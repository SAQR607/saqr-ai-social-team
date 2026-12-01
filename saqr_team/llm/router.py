"""Minimal multi-provider LLM router (Groq primary, Cloudflare Workers AI secondary).

Deliberately not a framework: providers are OpenAI-compatible HTTP endpoints,
outputs are validated with pydantic, and failure walks the provider list.
No provider, no task. Bounded retries only - never an infinite loop.

Rate-limit aware: a 429 puts THAT provider on a cooldown (honouring retry-after)
instead of hammering it, so the next provider in the list gets the request. If
every provider is cooling down the caller gets RateLimitError and the task simply
stays queued - capacity returns when the provider's window resets (Groq) or when
the Cloudflare free allocation resets (00:00 UTC). There is NO paid fallback path.
"""

from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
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


class RateLimitError(LLMError):
    """Provider said 429. The task is NOT failed permanently - it waits."""

    def __init__(self, message: str, *, retry_after: float = 0.0,
                 limit_type: str = "unknown") -> None:
        super().__init__(message)
        self.retry_after = float(retry_after)
        self.limit_type = limit_type


class ProviderQuotaError(RateLimitError):
    """Free daily allocation exhausted (Cloudflare Neurons). No paid upgrade exists
    in this codebase: the cooldown simply lasts until the free reset."""


class Provider(BaseModel):
    name: str
    base_url: str
    api_key: str
    model: str
    task_models: dict[str, str] = {}
    cooldown_until: float = 0.0  # epoch seconds - set after a 429, checked before reuse

    def model_for(self, task: str) -> str:
        return self.task_models.get(task.upper(), self.model)

    def cooling(self, now: float | None = None) -> bool:
        return self.cooldown_until > (now if now is not None else time.time())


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
        usage_recorder: Callable[..., None] | None = None,
    ) -> None:
        self.providers = list(providers if providers is not None else providers_from_env())
        # 120s: Cloudflare Workers AI needs >60s for the big editorial prompts
        # (WRITE_AR) - at 60s every fallback attempt died on ReadTimeout
        self._client = client or httpx.Client(timeout=120.0)
        self.retry_limit = retry_limit if retry_limit is not None else config.llm_retry_limit
        # None = don't touch the DB (unit tests); build_router() wires the real one
        self.usage_recorder = usage_recorder
        self.last_provider: str | None = None
        self.last_model: str | None = None
        self.last_usage: dict[str, int] = {}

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
            validate=lambda text: schema.model_validate(_extract_json(text)),
        )
        return payload

    def complete_text(
        self, *, system: str, user: str, task: str = "WRITE_AR", temperature: float = 0.7
    ) -> str:
        return self._complete(system=system, user=user, task=task, temperature=temperature,
                              want_json=False).strip()

    # -- internals ----------------------------------------------------------
    def _complete(
        self, *, system: str, user: str, task: str, temperature: float, want_json: bool,
        validate: Callable[[str], Any] | None = None,
    ) -> Any:
        if not self.providers:
            raise NoProviderError(
                "no LLM provider configured - set LLM_PROVIDERS and LLM_<NAME>_API_KEY "
                "(GitHub Secrets in production)"
            )
        failures: list[str] = []
        rate_limited_only = True
        quota_all = True  # every limit was a free-daily-allocation exhaustion
        last_limit: RateLimitError | None = None
        for provider in self.providers:
            # rate-limit-aware scheduling: never hammer a provider that said 429
            if provider.cooling():
                left = int(provider.cooldown_until - time.time())
                failures.append(f"{provider.name}: cooling down for {left}s (rate limit)")
                event("llm.provider_cooling", provider=provider.name, seconds_left=left)
                continue
            messages = [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ]
            for attempt in range(1, self.retry_limit + 1):
                try:
                    content = self._request(provider, messages, task, temperature, want_json)
                except RateLimitError as exc:
                    # bounded: no retry against a limit - cool down and move on
                    if not isinstance(exc, ProviderQuotaError):
                        quota_all = False
                    last_limit = exc
                    provider.cooldown_until = time.time() + _cooldown_seconds(exc)
                    failures.append(f"{provider.name}#{attempt}: {exc}")
                    event("llm.rate_limited", provider=provider.name, task=task,
                          limit_type=exc.limit_type,
                          cooldown_s=int(provider.cooldown_until - time.time()))
                    self._record_usage(provider, rate_limited=True)
                    break
                except (httpx.HTTPError, LLMError) as exc:
                    rate_limited_only = False
                    quota_all = False
                    failures.append(f"{provider.name}#{attempt}: {exc}")
                    event("llm.provider_error", provider=provider.name, task=task, attempt=attempt,
                          error=str(exc)[:300])
                    if _is_permanent(exc):
                        break  # bad key/quota -> do not burn the retry budget
                    continue
                if content:
                    # a model that answers prose instead of JSON is a bad response:
                    # retry the same provider, then fall through to the next one
                    if validate is not None:
                        try:
                            return validate(content)
                        except (ValidationError, LLMError, json.JSONDecodeError) as exc:
                            rate_limited_only = False
                            quota_all = False
                            failures.append(f"{provider.name}#{attempt}: invalid output: {exc}")
                            event("llm.invalid_output", provider=provider.name, task=task,
                                  attempt=attempt, error=str(exc)[:200])
                            continue
                    event("llm.ok", provider=provider.name, task=task, attempt=attempt)
                    return content
                rate_limited_only = False
                quota_all = False
                failures.append(f"{provider.name}#{attempt}: empty response")
        if failures and rate_limited_only:
            cls = ProviderQuotaError if quota_all else RateLimitError
            message = (
                "all configured providers are rate limited or out of free allocation - "
                "the task stays queued and resumes when capacity returns: "
                + " | ".join(failures[:6])
            )
            raise cls(message,
                      retry_after=last_limit.retry_after if last_limit else 0.0,
                      limit_type=last_limit.limit_type if last_limit else "unknown")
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
        if resp.status_code == 429:
            raise _rate_limit_error(resp, provider.name)
        if resp.status_code >= 400:
            raise LLMError(f"HTTP {resp.status_code}: {resp.text[:400]}")
        try:
            data = resp.json()
            content = (data["choices"][0]["message"]["content"] or "").strip()
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise LLMError(f"unexpected response shape: {exc}") from exc
        usage = data.get("usage") or {}
        self.last_provider, self.last_model = provider.name, provider.model_for(task)
        self.last_usage = {
            "prompt_tokens": int(usage.get("prompt_tokens") or 0),
            "completion_tokens": int(usage.get("completion_tokens") or 0),
        }
        self._record_usage(provider, prompt_tokens=self.last_usage["prompt_tokens"],
                           completion_tokens=self.last_usage["completion_tokens"])
        return content

    # -- rate limits / usage ------------------------------------------------
    def _record_usage(self, provider: Provider, *, prompt_tokens: int = 0,
                      completion_tokens: int = 0, rate_limited: bool = False) -> None:
        if not self.usage_recorder:
            return
        try:
            self.usage_recorder(provider.name, provider.model,
                                 prompt_tokens=prompt_tokens,
                                 completion_tokens=completion_tokens,
                                 rate_limited=rate_limited)
        except Exception as exc:  # usage accounting must never break a request
            event("llm.usage_skipped", provider=provider.name, error=str(exc)[:150])


def _is_permanent(exc: BaseException) -> bool:
    text = str(exc)
    return any(code in text for code in ("401", "403", "quota", "QUOTA", "insufficient_quota"))


def _seconds_to_utc_midnight() -> float:
    """Cloudflare's free allocation resets at 00:00 UTC - wait exactly that long."""
    now = datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(60.0, (tomorrow - now).total_seconds())


def _rate_limit_error(resp: httpx.Response, provider: str) -> RateLimitError:
    """Classify a 429: free-daily-allocation (Cloudflare) vs provider rate limit (Groq)."""
    text = resp.text.lower()
    retry_after = 0.0
    try:
        retry_after = float(resp.headers.get("retry-after") or 0)
    except ValueError:
        retry_after = 0.0

    if any(marker in text for marker in ("neuron", "daily limit", "free tier", "billing")):
        return ProviderQuotaError(
            f"{provider}: free daily allocation exhausted (no paid fallback configured): "
            f"{text[:200]}",
            retry_after=retry_after or _seconds_to_utc_midnight(),
            limit_type="daily",
        )

    # provider headers are more precise than the body (Groq publishes both)
    if (resp.headers.get("x-ratelimit-remaining-tokens") == "0") or "token" in text:
        limit_type = "tokens"
    elif (resp.headers.get("x-ratelimit-remaining-requests") == "0") or "request" in text:
        limit_type = "requests"
    else:
        limit_type = "unknown"
    return RateLimitError(
        f"{provider}: HTTP 429 ({limit_type}): {text[:200]}",
        retry_after=retry_after, limit_type=limit_type,
    )


def _cooldown_seconds(exc: RateLimitError) -> float:
    if exc.retry_after > 0:
        return min(exc.retry_after, 86400.0)
    if isinstance(exc, ProviderQuotaError):
        return 86400.0  # safe upper bound when the reset time is unknown
    return 60.0 if exc.limit_type == "tokens" else 15.0


def build_router() -> LLMRouter:
    """Factory used by agents and by the CLI."""
    return LLMRouter(usage_recorder=_usage_to_db)


def _usage_to_db(provider: str, model: str, **fields: Any) -> None:
    from ..db import get_db
    from ..memory import record_usage
    record_usage(get_db(), provider, model, **fields)


# Type alias so agents can annotate their dependency without importing httpx.
RouterFactory = Callable[[], LLMRouter]
