"""Controlled real-provider smoke test: sequential, tiny, quota-conscious.

Proves the two things unit tests cannot:
  1. each configured provider answers a small structured request (latency noted),
  2. Cloudflare produces a Pydantic-valid ContentBrief - the fallback that used
     to time out or echo the JSON schema back as its answer.

No concurrency (never fire two real requests at once), no publishing, no
credentials printed. Groq quota exhaustion is reported as SKIP, not FAIL -
hammering a rate-limited free tier would make things worse.

Usage (GitHub Actions): python scripts/llm_smoke.py   -> exit 0 = all green
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pydantic import BaseModel

from saqr_team.agents.editorial import EditorialAgent
from saqr_team.agents.schemas import ContentBrief
from saqr_team.llm.router import LLMRouter, Provider, providers_from_env


class Probe(BaseModel):
    answer: str
    score: int


def _quota_error(text: str) -> bool:
    low = text.lower()
    return any(m in low for m in ("429", "rate limit", "allocation", "cooldown"))


def tiny(provider: Provider) -> tuple[str, float, str]:
    router = LLMRouter([provider])
    started = time.monotonic()
    try:
        out = router.complete_json(
            system="أجب باختصار وبالعربية.",
            user='ما عاصمة مصر؟ أعد كائن JSON فقط: {"answer": "...", "score": 0}',
            schema=Probe, task="STRUCTURED",
        )
        return "PASS", time.monotonic() - started, f"answer={out.answer!r} score={out.score}"
    except Exception as exc:  # noqa: BLE001 - report, never crash the smoke run
        detail = f"{type(exc).__name__}: {str(exc)[:250]}"
        status = "SKIP" if _quota_error(detail) else "FAIL"
        return status, time.monotonic() - started, detail


def content_brief(provider: Provider) -> tuple[str, float, str]:
    agent = EditorialAgent(router=LLMRouter([provider]), db=None)
    started = time.monotonic()
    try:
        brief = agent.ask(
            "اكتب موجز محتوى: خطوة بخطوة لبناء أتمتة بسيطة بـ n8n للمبتدئين",
            ContentBrief, task="WRITE_AR",
        )
        ok = bool(brief.hook.strip() and len(brief.body) > 100 and brief.visual_spec.strip())
        detail = (f"hook={brief.hook[:60]!r} body_chars={len(brief.body)} "
                  f"visual={'yes' if brief.visual_spec.strip() else 'no'}")
        return ("PASS" if ok else "FAIL"), time.monotonic() - started, detail
    except Exception as exc:  # noqa: BLE001
        detail = f"{type(exc).__name__}: {str(exc)[:300]}"
        status = "SKIP" if _quota_error(detail) else "FAIL"
        return status, time.monotonic() - started, detail


def main() -> int:
    providers = {p.name: p for p in providers_from_env()}
    if not providers:
        print("[SMOKE] FAIL no providers configured (LLM_PROVIDERS / API keys)")
        return 1

    counts = {"PASS": 0, "FAIL": 0, "SKIP": 0}

    for name, provider in providers.items():
        status, seconds, detail = tiny(provider)
        counts[status] += 1
        print(f"[SMOKE] provider={name} tiny {status} {seconds:.1f}s {detail}")

    cf = providers.get("CLOUDFLARE")
    if cf is None:
        print("[SMOKE] FAIL CLOUDFLARE not configured")
        counts["FAIL"] += 1
    else:
        status, seconds, detail = content_brief(cf)
        counts["FAIL" if status == "SKIP" else status] += 1
        print(f"[SMOKE] provider=CLOUDFLARE brief {status} {seconds:.1f}s {detail}")

    print(f"[SMOKE] RESULT pass={counts['PASS']} fail={counts['FAIL']} "
          f"skip={counts['SKIP']}")
    return 1 if counts["FAIL"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
