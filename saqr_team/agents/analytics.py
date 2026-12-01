"""Analytics and Performance Agent.

Reads only metrics the platform actually returned. Anything unavailable is
reported in `metrics_missing` - never estimated, never invented.
"""

from __future__ import annotations

import json
from typing import Any

from ..config import config
from ..log import event
from .base import Agent
from .schemas import AnalyticsFindings

PLATFORM_METRICS = {
    "facebook": ["post_media_view", "post_total_media_view_unique",
                 "post_reactions_by_type_total", "post_clicks", "page_follows"],
    "instagram": ["reach", "views", "saved", "shares", "likes", "comments",
                  "profile_views", "follows"],
}


class AnalyticsAgent(Agent):
    name = "وكيل التحليلات والأداء"
    role = "يجمع المقاييس المتاحة فعلياً ويحوّلها إلى توصيات عملية للمدير التنفيذي"
    skills = ("analytics-and-reporting", "goals-and-kpis", "content-audit")
    task = "CLASSIFY"

    def collect(self, *, days: int = 7) -> dict[str, Any]:
        """Pull insights from Meta for everything we published. Degrades gracefully."""

        since = config.now().strftime("%Y-%m-%d")
        stored = 0
        missing: list[str] = []
        try:
            from ..platforms.insights import collect_insights  # late import: keeps tests offline

            rows = collect_insights(days=days)
        except Exception as exc:  # missing token / Meta error - never invent a number
            event("analytics.unavailable", error=str(exc)[:300])
            rows, missing = [], [f"insights_error: {type(exc).__name__}"]

        now = config.now().strftime("%Y-%m-%d %H:%M:%S")
        for row in rows:
            self.db.execute(
                "INSERT INTO analytics_daily(platform, content_id, metric, value, collected_at)"
                " VALUES(?,?,?,?,?)",
                (row["platform"], row.get("content_id"), row["metric"], float(row["value"]), now),
            )
            stored += 1
        summary = {"stored": stored, "since": since, "missing": missing,
                   "configured": bool(config.fb_page_token)}
        event("analytics.collected", **{k: v for k, v in summary.items() if k != "missing"})
        return summary

    def report(self, days: int = 7) -> AnalyticsFindings:
        rows = self.db.query(
            "SELECT platform, metric, SUM(value) AS total FROM analytics_daily "
            "WHERE collected_at >= datetime('now', ?) GROUP BY platform, metric "
            "ORDER BY platform, metric",
            (f"-{days} days",),
        )
        published = self.db.query(
            "SELECT platform, content_id, published_at FROM publish_log WHERE status='published'"
        )
        available = sorted({r["metric"] for r in rows})
        # IG's media metric is `saved`; treat it as the `saves` signal (never claim absent what exists)
        signals = available + (["saves"] if "saved" in available else [])
        missing = [m for m in {"saves", "shares", "reach"} if m not in signals]

        if not rows:
            return AnalyticsFindings(
                period=f"last {days} days",
                what_worked=[],
                what_failed=[],
                recommendations=[
                    "لا توجد مقاييس بعد: لا شيء نُشر أو صلاحية قراءة التحليلات غير مفعّلة من Meta."
                ],
                metrics_available=[],
                metrics_missing=missing + ["no data collected yet"],
            )

        context = json.dumps(
            [{"platform": r["platform"], "metric": r["metric"], "total": r["total"]} for r in rows],
            ensure_ascii=False,
        )
        return self.ask(
            "حوّل بيانات الأداء التالية إلى نتائج وتوصيات عملية.\n"
            f"عدد المنشورات المنشورة: {len(published)}\n"
            f"المقاييس المتاحة: {context}\n"
            f"مقاييس غائبة: {missing}\n"
            "التزم بما هو موجود فقط، واذكر بوضوح ما هو ناقص.",
            AnalyticsFindings,
            task="CLASSIFY",
        )
