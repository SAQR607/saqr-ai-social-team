"""Configuration. Every secret comes from the environment (GitHub Secrets / Worker secrets)."""

from __future__ import annotations

import os
from datetime import datetime
from zoneinfo import ZoneInfo


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env loader - no third-party dependency, never overrides real env vars."""
    if not os.path.exists(path):
        return
    for raw in open(path, encoding="utf-8"):
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


class Config:
    """Read once at import; tests may build a Config() after patching os.environ."""

    def __init__(self) -> None:
        self.env = _env("SAQR_ENV", "development")
        self.is_prod = self.env == "production"
        self.tz_name = _env("TZ_NAME", "Africa/Cairo")
        try:
            self.tz = ZoneInfo(self.tz_name)
        except Exception:  # timezone data missing -> fail loud, never silently use UTC
            raise ValueError(f"unknown TZ_NAME {self.tz_name!r}") from None
        self.log_level = _env("LOG_LEVEL", "INFO").upper()

        self.db_url = _env("DB_URL", "file:saqr.db")
        self.db_token = _env("DB_AUTH_TOKEN", "")

        self.llm_providers = [p.strip() for p in _env("LLM_PROVIDERS").split(",") if p.strip()]
        self.llm_retry_limit = int(_env("LLM_RETRY_LIMIT", "3") or "3")

        self.telegram_token = _env("TELEGRAM_BOT_TOKEN")
        self.telegram_owner_chat_id = _env("TELEGRAM_OWNER_CHAT_ID")
        self.telegram_webhook_secret = _env("TELEGRAM_WEBHOOK_SECRET")

        self.gate_url = _env("GATEWAY_URL")
        self.gh_pat = _env("GH_DISPATCH_PAT")

        self.meta_app_id = _env("META_APP_ID")
        self.meta_app_secret = _env("META_APP_SECRET")
        self.meta_api_version = _env("META_API_VERSION", "v23.0")
        self.fb_page_id = _env("FB_PAGE_ID")
        self.fb_page_token = _env("FB_PAGE_ACCESS_TOKEN")
        self.ig_user_id = _env("IG_USER_ID")
        self.ig_token = _env("IG_ACCESS_TOKEN")

        mode = _env("PUBLISH_MODE", "C").upper()
        self.publish_mode: str = mode if mode in {"A", "B", "C"} else "C"

        # publishing is a dry run until the owner explicitly turns it off
        self.dry_run: bool = _env("DRY_RUN", "1").lower() not in {"0", "false", "no"}
        # public URL root for media (IG/FB photo+video URLs must be publicly reachable)
        self.media_base_url = _env("MEDIA_BASE_URL").rstrip("/")

    # -- time ----------------------------------------------------------------
    def now(self) -> datetime:
        return datetime.now(self.tz)

    # -- LLM routing ---------------------------------------------------------
    # The two selected providers only: Groq (primary) and Cloudflare Workers AI
    # (secondary). Nothing else is added here - provider selection stays in
    # LLM_PROVIDERS and unknown names are simply not configured.
    DEFAULT_MODELS = {
        "GROQ": "llama-3.3-70b-versatile",
        "CLOUDFLARE": "@cf/zai-org/glm-4.7-flash",
    }
    DEFAULT_BASE_URLS = {
        "GROQ": "https://api.groq.com/openai/v1",
    }

    def provider_cfg(self, name: str) -> dict[str, str] | None:
        """LLM_<NAME>_BASE_URL / _API_KEY / _MODEL (+ optional _MODEL_<TASK>).

        Cloudflare Workers AI is the exception to the pattern: its endpoint is
        derived from the account id, and the credential is an API token.
        Groq has a fixed public endpoint, so only the key is required.
        """
        name = name.upper()
        if name == "CLOUDFLARE":
            return self._cloudflare_cfg()
        base = _env(f"LLM_{name}_BASE_URL") or self.DEFAULT_BASE_URLS.get(name)
        key = _env(f"LLM_{name}_API_KEY")
        if not base or not key:
            return None
        return {
            "name": name,
            "base_url": base.rstrip("/"),
            "api_key": key,
            "model": _env(f"LLM_{name}_MODEL") or self.DEFAULT_MODELS.get(name, "gpt-4o-mini"),
        }

    def _cloudflare_cfg(self) -> dict[str, str] | None:
        account = _env("LLM_CLOUDFLARE_ACCOUNT_ID")
        token = _env("LLM_CLOUDFLARE_API_TOKEN")
        if not account or not token:
            return None
        base = (_env("LLM_CLOUDFLARE_BASE_URL")
                or f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1")
        return {
            "name": "CLOUDFLARE",
            "base_url": base.rstrip("/"),
            "api_key": token,
            "model": _env("LLM_CLOUDFLARE_MODEL") or self.DEFAULT_MODELS["CLOUDFLARE"],
        }

    def task_model(self, provider: str, task: str) -> str | None:
        return _env(f"LLM_{provider.upper()}_MODEL_{task.upper()}") or None

    def ready(self) -> dict[str, bool]:
        """Health report: which integrations are configured (never prints values)."""
        return {
            "db": bool(self.db_url),
            "llm": any(self.provider_cfg(p) for p in self.llm_providers),
            "telegram": bool(self.telegram_token and self.telegram_owner_chat_id),
            "gateway": bool(self.gate_url),
            "meta": bool(self.fb_page_token and self.ig_token),
        }


config = Config()
