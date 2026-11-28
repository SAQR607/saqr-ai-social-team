"""Facebook Growth Agent - Facebook Page only. Never a blind copy of Instagram."""

from __future__ import annotations

from ..orchestrator.queue import ContentStore
from ..orchestrator.states import ContentStatus
from .base import Agent, save_post
from .schemas import ContentBrief, PlatformPost


class FacebookAgent(Agent):
    name = "وكيل النمو على فيسبوك"
    role = "ينمّي صفحة Facebook: منشورات تصل لجمهور متصل، ريلز لاكتشاف جمهور جديد، وتفاعل حقيقي"
    skills = ("facebook-strategy", "caption-writer", "platform-specs-and-validation")
    task = "WRITE_AR"

    def adapt(self, brief: ContentBrief) -> PlatformPost:
        post = self.ask(
            "حوّل الموجز إلى منشور فيسبوك أصلي (نسخة فيسبوك، ليست نسخة إنستغرام).\n"
            f"الموضوع: {brief.topic}\nالهدف: {brief.objective}\nالجمهور: {brief.audience}\n"
            f"خطاف موحّد: {brief.hook}\nالنص المرجعي:\n{brief.body}\n\n"
            "قواعد فيسبوك: فقرات قصيرة (سطران كحد أقصى)، سطر افتتاحي قوي قبل «عرض المزيد»، "
            "نقاط تعددية للخطوات، سؤال واحد للتفاعل، بدون هاشتاجات، حدود: 63,206 حرف "
            "لكن اكتب ≤ 1200 حرف عملياً.\n"
            "أعد text و visual_spec و slides (إن اخترت carousel بـ 5-7 شرائح، كل شرائح "
            "سطر واحد أو اثنان) و rationale.",
            PlatformPost,
            temperature=0.6,
        )
        if post.platform != "facebook":
            post.platform = "facebook"
        self._assert_adapted(post, brief)
        return post

    @staticmethod
    def _assert_adapted(post: PlatformPost, brief: ContentBrief) -> None:
        if not post.text.strip():
            raise ValueError("facebook post text is empty")
        if len(post.text) > 63000:
            raise ValueError("facebook post exceeds the platform limit")
        # blind duplication detector: the caption must not be the raw brief verbatim
        if post.text.strip() == brief.body.strip():
            raise ValueError("facebook post is an unadapted copy of the brief")

    def persist(self, content_id: str, post: PlatformPost, store: ContentStore | None = None) -> None:
        save_post(self.db, content_id, post, status=ContentStatus.DRAFTING, edited_by=self.name,
                  reason="facebook adaptation")
