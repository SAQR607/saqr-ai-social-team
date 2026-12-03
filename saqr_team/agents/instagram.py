"""Instagram Growth Agent - visual-first, saves and sends over likes."""

from __future__ import annotations

from ..log import event
from ..orchestrator.queue import ContentStore
from ..orchestrator.states import ContentStatus
from .base import Agent, save_post
from .schemas import ContentBrief, PlatformPost

HASHTAG_CAP = 5  # Instagram enforces 5 hashtags in the caption (2026 rule)


class InstagramAgent(Agent):
    name = "وكيل النمو على إنستغرام"
    role = "ينمّي إنستغرام: كاروسيلات تعليمية، ريلز بصوت مغلق، وهاشتاجات قليلة دقيقة"
    skills = ("instagram-growth", "carousel-writer", "hashtag-strategy", "social-seo",
              "reels-script")
    task = "WRITE_AR"

    def adapt(self, brief: ContentBrief, *, as_carousel: bool | None = None) -> PlatformPost:
        carousel = as_carousel if as_carousel is not None else len(brief.body) > 700
        post = self.ask(
            "حوّل الموجز إلى منشور إنستغرام أصلي، معاداً بناؤه للمنصة (ليس نسخة فيسبوك).\n"
            f"الموضوع: {brief.topic}\nالهدف: {brief.objective}\nالجمهور: {brief.audience}\n"
            f"خطاف: {brief.hook}\nالنص المرجعي:\n{brief.body}\n"
            f"الصيغة المطلوبة: {'كاروسيل' if carousel else 'منشور نصي/ريل'}\n\n"
            f"قواعد إنستغرام: كابشن ≤ 2200 حرف، أول سطر هو الخطاف (يظهر قبل «عرض المزيد»)، "
            f"الموجّه نحو الحفظ/الإرسال، هاشتاجات ≤ {HASHTAG_CAP} دقيقة ومحدّدة "
            "(لا هاشتاجات عملاقة)، الكلمات المفتاحية في أول سطرين لصالح البحث.\n"
            f"{('أعد slides بـ 5-7 شرائح (عنوان + سطر لكل شريحة)، ولا ترجع format=carousel إلا معها. إن لم تستطع، أعد منشوراً نصياً format=post.') if carousel else 'أعد نصاً واحداً منسقاً.'}",
            PlatformPost,
            temperature=0.6,
        )
        post.platform = "instagram"
        if not carousel:
            post.slides = []
        elif post.format == "carousel" and len(post.slides) < 3:
            # the model insisted on carousel without enough slides (twice in a
            # row in production): demote to a text post rather than fabricate
            # slides or burn retries on a broken shape
            event("post.carousel_demoted", content_hint=post.slides,
                  slides=len(post.slides))
            post.format = "post"
            post.slides = []
        post.hashtags = post.hashtags[:HASHTAG_CAP]
        self._assert_adapted(post, brief)
        return post

    @staticmethod
    def _assert_adapted(post: PlatformPost, brief: ContentBrief) -> None:
        if not post.text.strip():
            raise ValueError("instagram caption is empty")
        if len(post.text) > 2200:
            raise ValueError("instagram caption exceeds 2200 characters")
        if post.format == "carousel" and len(post.slides) < 3:
            raise ValueError("carousel needs at least 3 slides")
        if post.text.strip() == brief.body.strip():
            raise ValueError("instagram caption is an unadapted copy of the brief")

    def persist(self, content_id: str, post: PlatformPost, store: ContentStore | None = None) -> None:
        save_post(self.db, content_id, post, status=ContentStatus.DRAFTING, edited_by=self.name,
                  reason="instagram adaptation")
