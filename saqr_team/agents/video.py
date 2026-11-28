"""Video Production and Animation Agent.

Writes the concept, the Egyptian-Arabic voice-over script and a scene-by-scene
storyboard with timing, then hands a JSON job to the render workflow
(lemo-opuscar + FFmpeg on GitHub Actions - Phase 7). The rendered video must have
NO AI narration: music, SFX and voice-over timing markers only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..log import event
from .base import Agent
from .schemas import ContentBrief, VideoConcept

JOBS_DIR = Path(__file__).resolve().parents[2] / "video" / "jobs"
MAX_DURATION_S = 90


class VideoAgent(Agent):
    name = "وكيل الإنتاج المرئي"
    role = "يكتب مفهوم الفيديو والسكربت والمونتاج مشهداً بمشهد بلهجة مصرية، بلا تعليق صوتي مُولَّد"
    skills = ("short-form-video-script", "reels-script", "scripting-and-storyboarding")
    task = "SCRIPT"

    def concept(self, brief: ContentBrief, *, max_duration_s: int = 60) -> VideoConcept:
        if not 10 <= max_duration_s <= MAX_DURATION_S:
            raise ValueError(f"video duration must be 10..{MAX_DURATION_S}s")
        concept = self.ask(
            "اكتب مفهوم فيديو تعليمي قصير للفيديو التالي.\n"
            f"الموضوع: {brief.topic}\nالجمهور: {brief.audience}\nالهدف: {brief.objective}\n"
            f"خطاف: {brief.hook}\n\n"
            f"المدة القصوى {max_duration_s} ثانية. أسلوب whiteboard + motion graphics.\n"
            "قواعد صارمة:\n"
            "- voiceover_script: سكربت تعليق صوتي كامل بالعربية المصرية، يُسجَّله المالك بنفسه "
            "لذلك يجب أن يكون طبيعياً وسهل النطق. لا تذكر أي تعليمات إخراجية داخله.\n"
            "- scenes: 4 إلى 7 مشاهد، متتالية بلا تداخل (start_s يساوي end_s للسابق)، "
            "المجموع ≤ المدة المطلوبة.\n"
            "- كل scene: visual وصفه مرئي قابل للتنفيذ (أشكال، حركة، نص على الشاشة قصير ≤ 45 حرف)، "
            "voiceover الجزء المسموع خلاله، sfx من: whoosh, pop, tick, whoosh-reverse, riser, none، "
            "transition من: crossfade, cut, wipe.\n"
            "- on_screen_text: العربية فقط، بلا حروف لاتينية إلا المصطلحات التقنية.\n"
            "- hook أول 3 ثوانٍ: إما سؤال أو وعد محدد أو رقم حقيقي.",
            VideoConcept,
            temperature=0.7,
        )
        self._validate(concept, max_duration_s)
        return concept

    @staticmethod
    def _validate(concept: VideoConcept, max_duration_s: int) -> None:
        if not concept.voiceover_script.strip():
            raise ValueError("voice-over script is empty")
        if concept.duration_s > max_duration_s:
            raise ValueError(f"video is {concept.duration_s}s, budget is {max_duration_s}s")
        previous_end = 0.0
        for scene in concept.scenes:
            if scene.start_s < previous_end - 0.01:
                raise ValueError(f"scene {scene.number} overlaps the previous one")
            if scene.end_s <= scene.start_s:
                raise ValueError(f"scene {scene.number} has no duration")
            previous_end = scene.end_s
        if previous_end > max_duration_s + 0.5:
            raise ValueError("storyboard runs past the duration budget")

    # -- deliverables -------------------------------------------------------
    def storyboard_markdown(self, content_id: str, concept: VideoConcept) -> str:
        lines = [
            f"# Storyboard — {content_id}",
            f"\n**المفهوم:** {concept.concept}",
            f"**الجمهور:** {concept.target_audience}",
            f"**الأسلوب:** {concept.style} · **المدة:** {concept.duration_s}s",
            f"**الخطاف:** {concept.hook}",
            "\n> ⚠️ الفيديو النهائي **بدون تعليق صوتي مُولَّد**. الموسيقى والمؤثرات فقط، "
            "والتعليق يُسجَّله المالك ثم يُدمج عبر `voiceover_timing.srt`.",
            "\n| # | من–إلى | المشهد | النص على الشاشة | التعليق | المؤثر | الانتقال |",
            "|---|---|---|---|---|---|---|",
        ]
        for s in concept.scenes:
            lines.append(
                f"| {s.number} | {s.start_s:.1f}–{s.end_s:.1f} | {s.visual} | "
                f"{s.on_screen_text} | {s.voiceover} | {s.sfx} | {s.transition} |"
            )
        lines += ["\n## نص التعليق الصوتي الكامل (لتسجيل المالك)\n", concept.voiceover_script]
        lines += ["\n## نقاط التزامن (Voice-over timing)\n"]
        lines += [f"- {s.start_s:.1f}s → {s.end_s:.1f}s : {s.voiceover}" for s in concept.scenes]
        return "\n".join(lines)

    def write_job(self, content_id: str, concept: VideoConcept) -> Path:
        """Persist the production job. The render workflow reads exactly this file."""
        JOBS_DIR.mkdir(parents=True, exist_ok=True)
        job = {
            "content_id": content_id,
            "mode": "preview",  # style -> preview (approval gate) -> final
            "duration_s": concept.duration_s,
            "style": concept.style,
            "narration": None,  # mandatory: no AI voice-over
            "music": True,
            "sfx": True,
            "scenes": [s.model_dump() for s in concept.scenes],
            "voiceover_script": concept.voiceover_script,
            "voiceover_cues": [
                {"start": s.start_s, "end": s.end_s, "text": s.voiceover} for s in concept.scenes
            ],
        }
        job_path = JOBS_DIR / f"{content_id}.json"
        job_path.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding="utf-8")
        (JOBS_DIR / f"{content_id}.storyboard.md").write_text(
            self.storyboard_markdown(content_id, concept), encoding="utf-8"
        )
        event("video.job_written", content_id=content_id, scenes=len(concept.scenes),
              duration=concept.duration_s)
        return job_path

    def produce(self, brief: ContentBrief, content_id: str, *, max_duration_s: int = 60) -> Path:
        concept = self.concept(brief, max_duration_s=max_duration_s)
        return self.write_job(content_id, concept)

    # -- rendering (Phase 7) ------------------------------------------------
    @staticmethod
    def validate_job(job: dict[str, Any]) -> list[str]:
        """Pre-flight checks the render workflow runs before spending runner minutes."""
        issues: list[str] = []
        if job.get("narration"):
            issues.append("narration must be null - AI voice-over is forbidden")
        if not job.get("music"):
            issues.append("background music is required")
        if not job.get("scenes"):
            issues.append("no scenes")
        duration = float(job.get("duration_s") or 0)
        if duration > MAX_DURATION_S:
            issues.append(f"duration {duration}s exceeds {MAX_DURATION_S}s")
        if job.get("scenes"):
            last = max(float(s["end_s"]) for s in job["scenes"])
            if last > duration + 0.5:
                issues.append(f"storyboard ends at {last}s but duration is {duration}s")
        for scene in job.get("scenes", []):
            if len(str(scene.get("on_screen_text", ""))) > 45:
                issues.append(f"scene {scene.get('number')} on-screen text is too long")
        return issues
