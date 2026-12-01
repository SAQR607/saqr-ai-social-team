"""Insights reader - Meta returns only what we actually ask for.

Nothing here estimates or extrapolates: a metric that Meta does not return is
simply absent, and the Analytics Agent reports it as missing.
"""

from __future__ import annotations

from typing import Any

from ..config import config
from ..db import Database, get_db
from ..log import event
from .graph import GraphClient, GraphError

# One invalid metric makes Meta reject the WHOLE request (#100), so every name
# here must be one Meta still serves (see docs/platforminsights deprecations):
#   FB post_impressions/page_fans retired 2025-11-15 -> post_media_view/page_follows;
#   IG media uses `saved` (not `saves`), `impressions` dead for media after 2024-07-02.
# All FB entries are period=lifetime, all IG entries valid for FEED and REELS alike.
POST_METRICS = {
    "facebook": ["post_media_view", "post_total_media_view_unique",
                 "post_reactions_by_type_total", "post_clicks"],
    "instagram": ["reach", "views", "saved", "shares", "likes", "comments"],
}
# profile-level metrics keyed by platform (content_id is NULL for these)
# (metric, stored name, period): follower_count rejects period=lifetime,
# and page_fans is retired - day is what both accept now.
PROFILE_METRICS = {
    "facebook": ("page_follows", "page_follows", "day"),
    "instagram": ("follower_count", "follows", "day"),
}


def _values(payload: dict[str, Any], metric: str) -> float | None:
    for entry in payload.get("data", []):
        if entry.get("name") != metric:
            continue
        values = entry.get("values") or [{}]
        value = values[-1].get("value")
        if isinstance(value, dict):  # e.g. post_reactions_by_type_total
            return float(sum(value.values()))
        if value is not None:
            return float(value)
    return None


def _post_metrics(client: GraphClient, platform: str, external_id: str) -> dict[str, float]:
    wanted = POST_METRICS[platform]
    payload = client.get(f"{external_id}/insights", metric=",".join(wanted))
    return {name: value for name in wanted
            if (value := _values(payload, name)) is not None}


def _profile_metric(client: GraphClient, platform: str) -> dict[str, float]:
    metric, name, period = PROFILE_METRICS[platform]
    target = config.fb_page_id if platform == "facebook" else config.ig_user_id
    if not target:
        return {}
    payload = client.get(f"{target}/insights", metric=metric, period=period)
    value = _values(payload, metric)
    return {name: value} if value is not None else {}


def collect_insights(days: int = 7, *, db: Database | None = None,
                     page: GraphClient | None = None, ig: GraphClient | None = None) -> list[dict[str, Any]]:
    """One row per (platform, content_id, metric). Unavailable metrics are skipped."""
    db = db or get_db()
    published = db.query(
        "SELECT platform, content_id, external_id FROM publish_log "
        "WHERE status='published' AND external_id != '' "
        "AND published_at >= datetime('now', ?)", (f"-{days} days",)
    )
    clients: dict[str, GraphClient | None] = {
        "facebook": page if page is not None else (GraphClient(config.fb_page_token) if config.fb_page_token else None),
        "instagram": ig if ig is not None else (GraphClient(config.ig_token) if config.ig_token else None),
    }
    rows: list[dict[str, Any]] = []
    for row in published:
        client = clients.get(row["platform"])
        if client is None or not row["external_id"]:
            continue
        try:
            metrics = _post_metrics(client, row["platform"], row["external_id"])
        except GraphError as exc:  # one expired post must not kill the whole run
            event("insights.post_failed", content_id=row["content_id"], error=str(exc)[:200])
            continue
        for name, value in metrics.items():
            rows.append({"platform": row["platform"], "content_id": row["content_id"],
                         "metric": name, "value": value})

    for platform, client in clients.items():
        if client is None:
            continue
        try:
            for name, value in _profile_metric(client, platform).items():
                rows.append({"platform": platform, "content_id": None, "metric": name, "value": value})
        except GraphError as exc:
            event("insights.profile_failed", platform=platform, error=str(exc)[:200])
    return rows


__all__ = ["collect_insights"]
