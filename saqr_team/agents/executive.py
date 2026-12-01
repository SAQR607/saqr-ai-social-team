"""Executive Director - Chief AI Marketing Officer.

The only agent allowed to change the calendar, the pillar mix and publishing
priorities. Its authority is enforced by code: it has tools, not passwords.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

from ..config import config
from ..log import event
from .base import Agent
from .schemas import AnalyticsFindings, DirectorVerdict, OpportunityDecision, PlanList, TrendAssessment

PILLAR_MIX = {
    "P1": 18, "P2": 14, "P3": 11, "P4": 10, "P5": 7, "P6": 8,
    "P7": 6, "P8": 6, "P9": 6, "P10": 5, "P11": 5, "P12": 4,
}
PROMOTIONAL_CAP = 10  # percent - never exceeded without explicit owner approval


class ExecutiveDirector(Agent):
    name = "المدير التنفيذي"
    role = "مدير تسويق أول: يحدد الاستراتيجية، يوزّع الأولويات، يفوّض، ويقيّم الأداء بالدليل"
    skills = ("social-strategy", "brand-profile", "content-pillars", "audience-research",
              "competitor-analysis", "content-calendar")
    task = "PLAN"

    # -- authority ----------------------------------------------------------
    def record(self, decision: str, justification: str, refs: list[str] | None = None) -> str:
        decision_id = f"DEC-{config.now():%Y%m%d}-{uuid.uuid4().hex[:6].upper()}"
        self.db.execute(
            "INSERT INTO decisions(id, agent, decision, justification, refs, created_at)"
            " VALUES(?,?,?,?,?,?)",
            (decision_id, self.name, decision[:500], justification[:2000],
             json.dumps(refs or [], ensure_ascii=False),
             config.now().strftime("%Y-%m-%d %H:%M:%S")),
        )
        event("director.decision", id=decision_id, decision=decision[:80])
        return decision_id

    def pillar_mix(self) -> dict[str, int]:
        stored = self.db.get_setting("pillar_mix")
        return json.loads(stored) if stored else dict(PILLAR_MIX)

    def set_pillar_mix(self, mix: dict[str, int]) -> dict[str, int]:
        total = sum(mix.values())
        if total <= 0 or any(v < 0 for v in mix.values()):
            raise ValueError("pillar mix must be positive")
        normalised = {k: round(v * 100 / total) for k, v in mix.items()}
        self.db.set_setting("pillar_mix", json.dumps(normalised))
        self.record(f"تغيير توزيع الأعمدة إلى {normalised}",
                    "تدرّب على أداء الأعمدة — يُراجع أسبوعياً")
        return normalised

    # -- decisions ----------------------------------------------------------
    def evaluate_opportunity(self, trend: dict[str, Any], assessment: TrendAssessment,
                             backlog: list[dict[str, Any]]) -> OpportunityDecision:
        """Take / drop a qualified trend. Never invents performance data."""
        recent = self.db.query(
            "SELECT pillar, status FROM content_items WHERE created_at >= datetime('now','-7 days')"
        )
        by_pillar = {row["pillar"]: 0 for row in recent}
        for row in recent:
            by_pillar[row["pillar"]] = by_pillar.get(row["pillar"], 0) + 1
        decision = self.ask(
            "قرّر: هل نصنع محتوى عن هذه الفرصة الآن؟\n\n"
            f"العنوان: {trend['title']}\nالملخص: {assessment.summary}\n"
            f"الرابط: {trend['source_url']}\nالتحقق: {assessment.verified}\n"
            f"الصلة: {assessment.relevance} · التعليم: {assessment.educational_value} · "
            f"الإمكان: {assessment.content_potential}\nالزاوية المقترحة: {assessment.angle}\n"
            f"أسباب الوكيل: {assessment.reasons}\n\n"
            f"إنتاج آخر 7 أيام لكل عمود: {json.dumps(by_pillar, ensure_ascii=False)}\n"
            f"ما هو في التقويم بالفعل ({len(backlog)} عنصر): "
            f"{json.dumps([b['topic'] for b in backlog[:8]], ensure_ascii=False)}\n\n"
            "قواعد قرار: أكّد الأعمدة الأقل إنتاجاً داخل مزيجها. P6 الترويجية ≤ 10% من الإنتاج. "
            "إن تكرر الموضوع في التقويم أعد take=false مع السبب. "
            "أعد content_id = null دائماً (يُنشأ لاحقاً).",
            OpportunityDecision,
        )
        return decision

    def plan(self, backlog: list[dict[str, Any]], count: int = 3) -> list[OpportunityDecision]:
        """Choose today's production slate. Evidence based, never invented."""
        mix = self.pillar_mix()
        produced = self.db.query(
            "SELECT pillar, COUNT(*) AS n FROM content_items "
            "WHERE created_at >= datetime('now','-14 days') GROUP BY pillar"
        )
        evidence = {
            "mix": mix,
            "produced_14d": {r["pillar"]: r["n"] for r in produced},
            "open_items": len(backlog),
            "paused": self.db.paused,
            "mode": self.db.publish_mode,
        }
        result = self.ask(
            "اختر قائمة إنتاج اليوم (عدد مطلوب تساويه تماماً).\n"
            f"الدليل الحالي: {json.dumps(evidence, ensure_ascii=False)}\n"
            "لا تخترع أداءً. استخدم الدليل أعلاه فقط.\n"
            f"أعد قائمة items بطول {count} بالضبط، عمودان مختلفان على الأقل، priority بين 1 و5.",
            PlanList,
        )
        decisions = list(result.items)[:count]
        if not decisions:  # provider returned nothing usable - never silently plan nothing
            raise RuntimeError("executive plan came back empty")
        self.record(
            "خطة إنتاج اليوم: " + " · ".join(d.topic for d in decisions),
            f"مبني على: إنتاج 14 يوماً={evidence['produced_14d']}، مفتوح={evidence['open_items']}",
            [d.pillar or "" for d in decisions],
        )
        return decisions

    def evaluate(self, findings: AnalyticsFindings) -> str:
        """Turn real metrics into a strategy change, recorded in `decisions`."""
        text = self.ask(
            "راجع نتائج الأسبوع وقرّر تعديلًا واحداً على الأقل قابلاً للتنفيذ.\n"
            f"ما نجح: {findings.what_worked}\nما فشل: {findings.what_failed}\n"
            f"التوصيات: {findings.recommendations}\n"
            f"مقاييس متوفرة: {findings.metrics_available}\n"
            f"مقاييس ناقصة: {findings.metrics_missing}\n"
            "إذا كانت المقاييس ناقصة فقل ذلك صراحةً ولا تعتمد على تخمين.\n"
            "approved = true فقط إذا كان هناك دليل كافٍ، وrequired_changes = تعديل واحد قابل "
            "للتنفيذ هذا الأسبوع، وissues ذكر ما ناقص من مقاييس، وscore = رقم من 0 إلى 100 "
            "يعكس قوة الأدلة.",
            DirectorVerdict,
        )
        summary = f"مراجعة الأداء: score={text.score} · " + (text.required_changes or "بلا تعديل")
        return self.record(summary, " · ".join(text.issues) or "لا ملاحظات", findings.metrics_available)

    def production_allowed(self) -> tuple[bool, str]:
        """Pause flag is authoritative - it stops every pipeline immediately."""
        if self.db.paused:
            return False, "الإنتاج متوقف مؤقتاً من المالك (/resume للتشغيل)"
        return True, ""
