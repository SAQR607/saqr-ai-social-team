"""Content Strategy and Editorial Agent - turns a decision into a ready-to-produce brief."""

from __future__ import annotations

import json

from ..orchestrator.queue import ContentStore
from ..orchestrator.states import ContentStatus
from .base import Agent
from .schemas import ContentBrief, OpportunityDecision


class EditorialAgent(Agent):
    name = "وكيل التحرير والمحتوى"
    role = "يبني التقويم ويكتب الخطاف والنص الكامل ويلتزم بأعمدة العلامة واللهجتها"
    # 4 of 9 skills: Groq free TPM = 8000 tokens/request and the full 9-skill
    # prompt alone filled the window (HTTP 413 then 429 on every WRITE_AR).
    # The other 5 skills still exist in the repo; add back when TPM allows.
    skills = (
        "content-calendar", "hook-writer", "caption-writer",
        "educational-content-and-how-to",
    )
    task = "WRITE_AR"

    def brief(self, decision: OpportunityDecision, context: str = "") -> ContentBrief:
        prompt = (
            "اكتب موجز محتوى كاملاً لقرار الإنتاج التالي.\n"
            f"الموضوع: {decision.topic}\nالعمود: {decision.pillar or 'P1'}\n"
            f"الأولوية: {decision.priority}\nالمنصات: {', '.join(decision.platforms)}\n"
            f"يحتاج فيديو: {'نعم' if decision.needs_video else 'لا'}\n"
            f"سبب المدير التنفيذي: {decision.reason}\n"
            f"سياق إضافي: {context}\n\n"
            "المطلوب:\n"
            "- hook: أول سطر واحد يوقف التمرير (مصرية، صادق، بلا مبالغة).\n"
            "- body: النص الكامل. Facebook ≈ 600-1200 حرف، منسّق بفقرات قصيرة ونقاط "
            "حين يكون التعليمي، وبدون هاشتاجات (تُضاف لاحقاً).\n"
            "- visual_spec: ما يجب أن يظهر في الجرافيك (عنصر، تسلسل، ألوان بسيطة).\n"
            "- cta: دعوة واحدة أو نص فارغ.\n"
            "- references: روابط حقيقية فقط، وإن لم تتوفر اتركها فارغة.",
            )
        brief = self.ask(prompt, ContentBrief)
        self._validate(brief)
        return brief

    @staticmethod
    def _validate(brief: ContentBrief) -> None:
        if len(brief.body) < 200:
            raise ValueError("brief body is too short to be useful")
        if brief.hook and brief.hook.strip() == brief.body.strip()[: len(brief.hook)]:
            pass  # hook repeated as opening line is fine
        if not brief.topic or not brief.objective:
            raise ValueError("brief is missing topic/objective")

    def persist(self, brief: ContentBrief, decision: OpportunityDecision,
                store: ContentStore | None = None) -> str:
        store = store or ContentStore(self.db)
        platform = "both" if len(decision.platforms) > 1 else decision.platforms[0]
        content_id = store.create(
            pillar=decision.pillar or "P1",
            topic=brief.topic or decision.topic,
            platform=platform,
            format="post",
            objective=brief.objective,
            audience=brief.audience,
            hook=brief.hook,
            body=brief.body,
            visual_spec=brief.visual_spec,
            priority=decision.priority,
            status=ContentStatus.PLANNED,
            source_refs=json.dumps(brief.references, ensure_ascii=False),
        )
        return content_id

    def schedule(self, content_id: str, when: str) -> None:
        """`when` is an ISO local time string (Africa/Cairo)."""
        self.db.execute(
            "UPDATE content_items SET scheduled_at=?, status=?, updated_at=datetime('now')"
            " WHERE id=?",
            (when, ContentStatus.SCHEDULED, content_id),
        )
