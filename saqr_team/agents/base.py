"""Agent base: system prompt = role + brand + selected skills. Everything else is
the agent's own code - no framework."""

from __future__ import annotations

import json
from pathlib import Path
from typing import TYPE_CHECKING, TypeVar

if TYPE_CHECKING:  # circular import at runtime - only needed for annotations
    from .schemas import PlatformPost

from pydantic import BaseModel

from ..db import Database, get_db
from ..llm.budget import PROMPT_TOKEN_BUDGET, compact_schema, estimate_tokens
from ..llm.router import LLMRouter, RequestTooLargeError, build_router
from ..log import event
from .brand import BRAND, VOICE_RULES

T = TypeVar("T", bound=BaseModel)

SKILL_ROOT = Path(__file__).resolve().parents[2] / ".opencode" / "skills"
# per skill - enough for the method, small enough for the prompt. 1500 (was 2600):
# editorial loads 9 skills and Groq free tier rejects any request over 8000 tokens.
MAX_SKILL_CHARS = 1500


def load_skill(name: str) -> str:
    """Read a skill's SKILL.md, drop the YAML front matter, cap its size."""
    path = SKILL_ROOT / name / "SKILL.md"
    if not path.exists():
        return ""
    text = path.read_text(encoding="utf-8", errors="replace")
    if text.startswith("---"):
        parts = text.split("---", 2)
        text = parts[2] if len(parts) > 2 else text
    text = text.strip()
    if len(text) > MAX_SKILL_CHARS:
        text = text[:MAX_SKILL_CHARS] + "\n… (truncated)"
    return f"\n\n### مهارة: {name}\n{text}"


class Agent:
    """Base class. Subclasses set name/role/skills and implement their methods."""

    name: str = "agent"
    role: str = "specialist"
    skills: tuple[str, ...] = ()
    task: str = "STRUCTURED"

    def __init__(self, router: LLMRouter | None = None, db: Database | None = None) -> None:
        self.router = router or build_router()
        self.db = db or get_db()
        self._skills_text: str | None = None

    # -- prompts ------------------------------------------------------------
    def skill_context(self) -> str:
        if self._skills_text is None:
            self._skills_text = "".join(load_skill(name) for name in self.skills)
        return self._skills_text

    def _mandatory(self) -> str:
        """Context A - identity, tone, security rules. Never trimmed."""
        return (
            f"أنت {self.name} داخل فريق Saqr AI الخاص بعلامة Saqr7.\n"
            f"دورك: {self.role}.\n"
            "تعمل ضمن منظمة تسويق حقيقية: أداتك المخرجات منظومة، وقراراتك مبرَّرة بالبيانات، "
            "وليس لديك صلاحية تجاوز حدود العلامة أو المالك.\n"
            "لا تخترع حقائق أو أرقاماً أو روابط. إن لم تتوفر معلومة، قل إنها غير متاحة.\n"
            f"{BRAND}\n{VOICE_RULES}"
        )

    def system_prompt(self) -> str:
        return self._mandatory() + self.skill_context()

    def budgeted_system(self, user: str, extra: str = "") -> str:
        """Task-specific context (skills) is trimmed first when the request
        would exceed the token budget; mandatory context is never dropped.

        `extra` is content appended to the system message itself (e.g. the
        schema block): it must consume budget here, not after the trim.
        """
        mandatory = self._mandatory()
        skills = self.skill_context()
        room = (PROMPT_TOKEN_BUDGET - estimate_tokens(mandatory)
                - estimate_tokens(user) - estimate_tokens(extra))
        if room <= 0:
            event("llm.over_budget", agent=self.name,
                  mandatory_tokens=estimate_tokens(mandatory),
                  user_tokens=estimate_tokens(user), budget=PROMPT_TOKEN_BUDGET)
            return mandatory + extra
        if estimate_tokens(skills) > room:
            marker = "\n… (trimmed to token budget)"
            avail = room - estimate_tokens(marker)
            if avail <= 0:
                return mandatory + extra  # no room left for task context at all
            trimmed = skills[: avail * 2]
            event("llm.skills_trimmed", agent=self.name,
                  from_tokens=estimate_tokens(skills),
                  to_tokens=estimate_tokens(trimmed))
            return mandatory + trimmed + marker + extra
        return mandatory + skills + extra

    def ask(self, user: str, schema: type[T], *, temperature: float = 0.4,
            task: str | None = None) -> T:
        """Validated structured output. Raises LLMError when every provider fails."""
        # a trailing comma in a caller's prompt block makes it a 1-tuple, which
        # serializes as content=[...] and is rejected by the provider (HTTP 400)
        if not isinstance(user, str):
            raise TypeError(f"{self.name}: prompt must be str, got {type(user).__name__} "
                            "- check for a trailing comma in the prompt tuple/parens")
        # The schema travels with the INSTRUCTIONS (system), never in the task
        # data (user): Cloudflare glm-4.7-flash echoed a schema it found in the
        # user message straight back as its answer (3/3 attempts in production).
        block = (
            "\n\nأعد كائن JSON واحد فقط بالمفاتيح والأنواع التالية بقيم حقيقية "
            "من محتوى المهمة — وليس المخطط أو الهيكل نفسه، بدون شرح وبدون نص إضافي:\n"
            f"{compact_schema(schema)}"
        )
        system = self.budgeted_system(user, block)
        try:
            result = self.router.complete_json(
                system=system, user=user, schema=schema,
                task=task or self.task, temperature=temperature,
            )
        except RequestTooLargeError:
            # provider rejected the size: mandatory context only, one reduced retry
            system = self._mandatory() + block
            event("llm.retry_compacted", agent=self.name,
                  estimated_tokens=estimate_tokens(system) + estimate_tokens(user))
            result = self.router.complete_json(
                system=system, user=user, schema=schema,
                task=task or self.task, temperature=temperature,
            )
        event("agent.output", agent=self.name, kind=schema.__name__)
        return result

    def write(self, user: str, *, temperature: float = 0.7, task: str = "WRITE_AR") -> str:
        if not isinstance(user, str):
            raise TypeError(f"{self.name}: prompt must be str, got {type(user).__name__} "
                            "- check for a trailing comma in the prompt tuple/parens")
        system = self.budgeted_system(user)
        try:
            return self.router.complete_text(
                system=system, user=user, task=task, temperature=temperature
            )
        except RequestTooLargeError:
            return self.router.complete_text(
                system=self._mandatory(), user=user, task=task, temperature=temperature
            )


def save_post(db: "Database", content_id: str, post: "PlatformPost", *, status, edited_by: str,
              reason: str) -> None:
    """Store one platform's adaptation.

    `qc_json.posts[platform]` keeps both versions when an item targets facebook AND
    instagram (publishing reads it per platform); `body` always mirrors the latest.
    """
    from ..orchestrator.queue import ContentStore

    store = ContentStore(db)
    item = store.get(content_id)
    qc = dict(item.get("qc_json") or {})
    qc.setdefault("posts", {})[post.platform] = {
        "text": post.text,
        "format": post.format,
        "visual_spec": post.visual_spec,
        "slides": post.slides,
        "hashtags": post.hashtags,
    }
    db.execute(
        "UPDATE content_items SET format=?, body=?, visual_spec=?, qc_json=?, status=?, "
        "updated_at=datetime('now') WHERE id=?",
        (post.format if item.get("format") not in {"video", "reel"} else item["format"],
         post.text, post.visual_spec, json.dumps(qc, ensure_ascii=False),
         str(status), content_id),
    )
    store.version(content_id, post.text, hook=item.get("hook", ""), edited_by=edited_by,
                  reason=reason)
