"""Structured outputs. Every agent returns one of these - never free text."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator


class TrendAssessment(BaseModel):
    """Trend Intelligence Agent -> Executive Director."""

    title: str
    summary: str = Field(description="واضح ومختصر بالعربية")
    source_url: str
    published_at: str | None = None
    verified: Literal["CONFIRMED", "RUMOR"] = "RUMOR"
    relevance: int = Field(ge=0, le=100, description="صلة العلامة Saqr7")
    educational_value: int = Field(ge=0, le=100)
    content_potential: int = Field(ge=0, le=100)
    verdict: Literal["PURSUE", "ARCHIVE"]
    reasons: str
    angle: str = Field("", description="زاوية المحتوى المقترحة بالعربية")

    @field_validator("verdict", mode="before")
    @classmethod
    def _verdict_alias(cls, v: object) -> object:
        # models answer SKIP/NO - only PURSUE means go, everything else archives
        if isinstance(v, str) and v.strip().upper() not in {"PURSUE", "ARCHIVE"}:
            return "ARCHIVE"
        return v

    @field_validator("reasons", mode="before")
    @classmethod
    def _reasons_list(cls, v: object) -> object:
        if isinstance(v, list):
            return " · ".join(str(x) for x in v)
        return v


class OpportunityDecision(BaseModel):
    """Executive Director -> Editorial Agent."""

    take: bool = False  # omitted field = no explicit consent to produce
    content_id: str | None = None
    pillar: str | None = None
    topic: str
    reason: str
    priority: int = Field(default=3, ge=1, le=5)
    platforms: list[str] = Field(default_factory=lambda: ["facebook", "instagram"])
    needs_video: bool = False
    deadline: str | None = None

    @field_validator("priority", mode="before")
    @classmethod
    def _priority_coerce(cls, v: object) -> object:
        # models send "High"/8 - map words, clamp numbers into 1..5
        if isinstance(v, str):
            v = {"high": 5, "medium": 3, "low": 1}.get(v.strip().lower(), 3)
        if isinstance(v, (int, float)):
            return max(1, min(5, int(v)))
        return v


class PlanList(BaseModel):
    """Executive Director's daily production slate."""

    items: list[OpportunityDecision]


class ContentBrief(BaseModel):
    """Editorial Agent -> platform agents."""

    topic: str
    objective: str
    audience: str
    hook: str = Field(description="أول سطر بالعربية المصرية — يوقف التمرير")
    body: str = Field(description="النص الكامل بالعربية المصرية غير الرسمية")
    visual_spec: str = Field(description="وصف مرئي قابل للتنفيذ")
    cta: str = ""
    references: list[str] = Field(default_factory=list, description="روابط مصادر حقيقية فقط")


class PlatformPost(BaseModel):
    """Facebook / Instagram agent -> Creative Studio + publishing."""

    platform: Literal["facebook", "instagram"]
    text: str
    hashtags: list[str] = Field(default_factory=list)
    format: Literal["post", "carousel", "reel", "story", "question"] = "post"
    visual_spec: str = ""
    slides: list[str] = Field(default_factory=list, description="شرائح الكاروسيل إن وُجد")
    rationale: str = ""


class Scene(BaseModel):
    number: int
    start_s: float
    end_s: float
    visual: str = Field(description="وصف المشهد")
    on_screen_text: str = ""
    voiceover: str = ""
    sfx: str = "whoosh"
    transition: str = "crossfade"
    # render template used by the cloud renderer (empty = picked by build_film.py)
    layout: Literal["", "hook", "flow", "cards", "outro"] = ""


class VideoConcept(BaseModel):
    """Video Agent -> production job."""

    concept: str
    target_audience: str
    hook: str
    voiceover_script: str = Field(description="سكربت تعليق صوتي كامل بالعربية المصرية")
    scenes: list[Scene]
    duration_s: int = Field(ge=10, le=90)
    style: Literal["whiteboard", "motion_graphics", "hybrid", "2d"] = "whiteboard"


class CardSpec(BaseModel):
    """Creative Studio's own layout model - the LLM never emits raw HTML."""

    headline: str = Field(description="سطر رئيسي واحد قوي بالعربية")
    bullets: list[str] = Field(default_factory=list, description="2-4 نقاط، كل نقطة ≤ 90 حرف")
    cta: str = ""
    pillar: str = "P1"


class DirectorVerdict(BaseModel):
    """Quality gate - QC agent or Executive Director."""

    approved: bool
    score: int = Field(default=0, ge=0, le=100)
    issues: list[str] = Field(default_factory=list)
    required_changes: str = ""

    @field_validator("issues", mode="before")
    @classmethod
    def _issues_scalar(cls, v: object) -> object:
        if isinstance(v, str):
            return [v] if v.strip() else []
        return v

    @field_validator("required_changes", mode="before")
    @classmethod
    def _changes_list(cls, v: object) -> object:
        if isinstance(v, list):
            return " · ".join(str(x) for x in v)
        return v


class AnalyticsFindings(BaseModel):
    """Analytics Agent -> Executive Director."""

    period: str
    what_worked: list[str]
    what_failed: list[str]
    follower_delta: int = 0
    recommendations: list[str] = Field(default_factory=list)
    metrics_available: list[str] = Field(default_factory=list)
    metrics_missing: list[str] = Field(default_factory=list)
