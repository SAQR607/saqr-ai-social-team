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
import random
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Iterable, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from ..config import config
from ..log import event, register_secret
from .budget import PROMPT_TOKEN_BUDGET, estimate_tokens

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


class RequestTooLargeError(LLMError):
    """HTTP 413: the request itself exceeds the model token limit.

    Never retried unchanged - the caller must compact the prompt and resend.
    """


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


# a rate limit that expires within this many seconds is waited out in-place:
# capacity returns faster than a fallback round-trip costs (CF timeouts are 120s)
_SHORT_WAIT = 60.0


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


class ProviderState:
    """Durable provider state shared across GitHub Actions runs.

    Cooldowns and the in-flight lease live in the shared database (settings
    table) because several workflow runs can execute at the same time - a
    cooldown held only in one Python process is invisible to the others.
    """

    LEASE_TTL = 190.0  # >= cooldown wait (60s) + httpx timeout (120s): an
    # in-flight request (including its short-window wait) holds the lease

    @staticmethod
    def _db():
        from ..db import get_db
        return get_db()

    def cooldown(self, provider: str) -> float:
        try:
            raw = self._db().get_setting(f"llm_cd_{provider}")
            return float(raw.split("|", 1)[0]) if raw else 0.0
        except Exception:  # state must never break a request
            return 0.0

    def set_cooldown(self, provider: str, until: float, limit_type: str) -> None:
        try:
            self._db().set_setting(f"llm_cd_{provider}", f"{until:.0f}|{limit_type}")
        except Exception as exc:
            event("llm.state_skipped", provider=provider, error=str(exc)[:150])

    def acquire(self, provider: str, *, ttl: float = LEASE_TTL, wait: float = 6.0) -> bool:
        """Bounded lease so concurrent runs never fire at the same window."""
        db = self._db()
        key = f"llm_lease_{provider}"
        deadline = time.time() + wait
        while True:
            now = time.time()
            changed = db.execute(
                "UPDATE settings SET value=? WHERE key=? "
                "AND (value IS NULL OR CAST(value AS REAL) <= ?)",
                (f"{now + ttl:.0f}", key, now),
            )
            if not changed:
                changed = db.execute(
                    "INSERT INTO settings(key, value) SELECT ?, ? "
                    "WHERE NOT EXISTS (SELECT 1 FROM settings WHERE key=?)",
                    (key, f"{now + ttl:.0f}", key),
                )
            if changed:
                return True
            if time.time() >= deadline:
                return False
            time.sleep(1.0)

    def release(self, provider: str) -> None:
        try:
            self._db().execute(
                "UPDATE settings SET value='0' WHERE key=?", (f"llm_lease_{provider}",))
        except Exception:
            pass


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
        state: ProviderState | None = None,
    ) -> None:
        self.providers = list(providers if providers is not None else providers_from_env())
        # 120s: Cloudflare Workers AI needs >60s for the big editorial prompts
        # (WRITE_AR) - at 60s every fallback attempt died on ReadTimeout
        self._client = client or httpx.Client(timeout=120.0)
        self.retry_limit = retry_limit if retry_limit is not None else config.llm_retry_limit
        # None = don't touch the DB (unit tests); build_router() wires the real one
        self.usage_recorder = usage_recorder
        self.state = state
        if state is not None:  # a cooldown set by an earlier run still applies here
            for provider in self.providers:
                provider.cooldown_until = max(
                    provider.cooldown_until, state.cooldown(provider.name))
        self.last_provider: str | None = None
        self.last_model: str | None = None
        self.last_usage: dict[str, int] = {}
        self.last_estimate: int = 0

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
        def validate(text: str) -> T:
            obj = _extract_json(text)
            if _looks_like_schema(obj):
                raise LLMError("model returned the JSON schema instead of content")
            return schema.model_validate(obj)

        payload = self._complete(
            system=system,
            user=user,
            task=task,
            temperature=temperature,
            want_json=True,
            validate=validate,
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
        self.last_estimate = estimate_tokens(system) + estimate_tokens(user)
        event("llm.request", task=task, estimated_tokens=self.last_estimate,
              budget=PROMPT_TOKEN_BUDGET)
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
            repaired = False  # one controlled repair nudge per provider, not a loop
            for attempt in range(1, self.retry_limit + 1):
                if self.state is not None and not self.state.acquire(provider.name):
                    raise RateLimitError(
                        f"{provider.name}: another run holds the provider lease",
                        retry_after=5.0, limit_type="busy")
                try:
                    content = self._request(provider, messages, task, temperature, want_json)
                except RequestTooLargeError:
                    raise  # never resend an oversized body unchanged
                except RateLimitError as exc:
                    # bounded: no hammering - but a short window (TPM/RPM)
                    # returns in seconds: wait it out and retry THIS provider
                    # before falling back (Groq 429s observed at 4-23s)
                    if not isinstance(exc, ProviderQuotaError):
                        quota_all = False
                    last_limit = exc
                    cooldown = _cooldown_seconds(exc)
                    provider.cooldown_until = time.time() + cooldown
                    if self.state is not None:
                        self.state.set_cooldown(provider.name, provider.cooldown_until,
                                                exc.limit_type)
                    failures.append(f"{provider.name}#{attempt}: {exc}")
                    event("llm.rate_limited", provider=provider.name, task=task,
                          limit_type=exc.limit_type,
                          cooldown_s=int(provider.cooldown_until - time.time()))
                    self._record_usage(provider, rate_limited=True)
                    if cooldown <= _SHORT_WAIT and attempt < self.retry_limit:
                        time.sleep(cooldown + 0.5)
                        continue
                    break
                except (httpx.HTTPError, LLMError) as exc:
                    rate_limited_only = False
                    quota_all = False
                    failures.append(f"{provider.name}#{attempt}: {exc}")
                    event("llm.provider_error", provider=provider.name, task=task, attempt=attempt,
                          error=str(exc)[:300])
                    if _is_permanent(exc):
                        break  # bad key/quota -> do not burn the retry budget
                    if attempt < self.retry_limit:
                        time.sleep(_backoff_seconds(attempt))  # exponential backoff + jitter
                    continue
                finally:
                    if self.state is not None:
                        self.state.release(provider.name)
                if content:
                    # a model that answers prose instead of JSON is a bad response:
                    # one repair nudge, then fall through to the next provider
                    if validate is not None:
                        try:
                            return validate(content)
                        except (ValidationError, LLMError, json.JSONDecodeError) as exc:
                            rate_limited_only = False
                            quota_all = False
                            failures.append(f"{provider.name}#{attempt}: invalid output: {exc}")
                            event("llm.invalid_output", provider=provider.name, task=task,
                                  attempt=attempt, error=str(exc)[:200])
                            if not repaired:
                                repaired = True
                                messages.append({"role": "assistant", "content": content[:4000]})
                                messages.append({"role": "user", "content":
                                    f"هذه المخرجات غير صالحة: {str(exc)[:300]}. "
                                    "أعد كائن JSON واحد بقيم حقيقية ملء من المهمة "
                                    "(وليس المخطط أو الهيكل نفسه) بدون أي نص آخر."})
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
        if resp.status_code == 413:
            # request bigger than the model limit (Groq TPM) - the caller must
            # compact the prompt; a cooldown would not make the same body fit
            raise RequestTooLargeError(
                f"{provider.name}: HTTP 413 request exceeds the model token limit: "
                f"{resp.text[:300]}")
        if resp.status_code == 429:
            raise _rate_limit_error(resp, provider.name)
        if resp.status_code >= 400:
            # shape = role:type:len per message: a 400 about messages.* is
            # otherwise undebuggable from a 400-char response excerpt
            shapes = [f"{m.get('role')}:{type(m.get('content')).__name__}:{len(str(m.get('content')))}"
                      for m in messages]
            raise LLMError(f"HTTP {resp.status_code} [{'; '.join(shapes)}]: {resp.text[:800]}")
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
        event("llm.usage", provider=provider.name, model=self.last_model,
              prompt_tokens=self.last_usage["prompt_tokens"],
              completion_tokens=self.last_usage["completion_tokens"],
              estimated_prompt_tokens=self.last_estimate)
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


def _backoff_seconds(attempt: int) -> float:
    """Exponential backoff with jitter for transient failures (timeouts/5xx)."""
    return min(8.0, 0.5 * (2 ** (attempt - 1))) + random.uniform(0.0, 0.5)


_SCHEMA_KEYS = frozenset({
    "type", "properties", "required", "description", "title", "items", "enum",
    "format", "$schema", "$defs", "definitions", "anyOf", "allOf", "oneOf",
    "default", "examples",
})


def _looks_like_schema(obj: dict[str, Any]) -> bool:
    """Cloudflare answered with the injected JSON schema itself - never accept it.

    A real content object always carries data fields, so a dict made only of
    schema keywords (or one containing `properties`/`$schema`) is the echo.
    """
    keys = set(obj)
    return bool(keys & {"properties", "$schema", "$defs"}) or (
        bool(keys) and "type" in keys and keys <= _SCHEMA_KEYS
    )


def _seconds_to_utc_midnight() -> float:
    """Cloudflare's free allocation resets at 00:00 UTC - wait exactly that long."""
    now = datetime.now(timezone.utc)
    tomorrow = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(60.0, (tomorrow - now).total_seconds())


_DAILY_MARKERS = ("neuron", "daily limit", "free daily", "billing", "per day", "resets at")


def _rate_limit_error(resp: httpx.Response, provider: str) -> RateLimitError:
    """Classify a 429: minute-window (TPM/RPM) vs free-daily exhaustion.

    "free tier" is deliberately NOT a daily marker: Groq's free-tier TPM
    rejections mention the free tier but reset every minute - labelling them
    `daily` used to send the task to sleep for a day when it only needed seconds.
    """
    text = resp.text.lower()
    retry_after = 0.0
    try:
        retry_after = float(resp.headers.get("retry-after") or 0)
    except ValueError:
        retry_after = 0.0

    if any(marker in text for marker in _DAILY_MARKERS):
        # ...unless the provider explicitly names a minute window: Groq's body
        # says "tokens per minute (TPM): Limit 8000" and still mentions other
        # limits later - the window it names for THIS rejection is the truth
        if not ("per minute" in text or "tpm" in text or "rpm" in text):
            return ProviderQuotaError(
                f"{provider}: free daily allocation exhausted (no paid fallback configured): "
                f"{text[:200]}",
                retry_after=retry_after or _seconds_to_utc_midnight(),
                limit_type="daily",
            )

    # provider headers are more precise than the body (Groq publishes both)
    if ("token" in text or "tpm" in text or "per minute" in text
            or resp.headers.get("x-ratelimit-remaining-tokens") == "0"):
        limit_type = "tokens"
    elif ("request" in text or "rpm" in text
          or resp.headers.get("x-ratelimit-remaining-requests") == "0"):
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
    return LLMRouter(usage_recorder=_usage_to_db, state=ProviderState())


def _usage_to_db(provider: str, model: str, **fields: Any) -> None:
    from ..db import get_db
    from ..memory import record_usage
    record_usage(get_db(), provider, model, **fields)


# Type alias so agents can annotate their dependency without importing httpx.
RouterFactory = Callable[[], LLMRouter]
