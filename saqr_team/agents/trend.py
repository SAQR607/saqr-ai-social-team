"""Trend Intelligence and Research Agent.

Collection is deterministic (RSS / Hacker News / GitHub) and free - no paid search
API. The agent's judgement is applied only to a short, pre-filtered list, so the
job stays inside free inference quotas.
"""

from __future__ import annotations

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.parse import urlparse

import feedparser
import httpx

from ..log import event
from .base import Agent
from .schemas import TrendAssessment

USER_AGENT = "saqr-ai-social-team/1.0 (+https://saqr-ai.tech)"

FEEDS: list[tuple[str, str]] = [
    ("Google AI Blog", "https://blog.google/technology/ai/rss/"),
    ("TechCrunch AI", "https://techcrunch.com/category/artificial-intelligence/feed/"),
    ("The Verge AI", "https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"),
    ("VentureBeat AI", "https://venturebeat.com/category/ai/feed/"),
    ("MIT Tech Review AI", "https://www.technologyreview.com/topic/artificial-intelligence/feed"),
    ("arXiv cs.AI", "http://export.arxiv.org/rss/cs.AI"),
    ("n8n Blog", "https://blog.n8n.io/rss/"),
    ("Python Weekly", "https://pythonweekly.com/feed"),
    ("GitHub Blog", "https://github.blog/feed/"),
]

HN_URL = "https://hn.algolia.com/api/v1/search?tags=story&hitsPerPage=30&numericFilters=points%3E40"
GITHUB_URL = (
    "https://api.github.com/search/repositories?q=stars:%3E800+pushed:%3E"
    "{date}&sort=stars&order=desc&per_page=15"
)

RELEVANCE_TERMS = re.compile(
    r"\b(ai|llm|agent|agents|n8n|automation|python|open.?source|gpt|claude|gemini|"
    r"model|robotics|rag|workflow|api|github|chatbot|assistant|deepseek|mistral|"
    r"anthropic|openai|inference|video generation|embedding)\b",
    re.IGNORECASE,
)


def url_key(url: str) -> str:
    parsed = urlparse(url)
    clean = f"{parsed.netloc}{parsed.path}".rstrip("/").lower()
    return hashlib.sha1(clean.encode()).hexdigest()[:16]


def age_days(published: datetime | None) -> int | None:
    if published is None:
        return None
    if published.tzinfo is None:
        published = published.replace(tzinfo=timezone.utc)
    return max(0, (datetime.now(timezone.utc) - published).days)


def parse_entry(entry: Any) -> dict[str, Any]:
    published = None
    for attr in ("published_parsed", "updated_parsed"):
        value = getattr(entry, attr, None)
        if value:
            published = datetime(*value[:6], tzinfo=timezone.utc)
            break
    link = getattr(entry, "link", "") or ""
    return {
        "title": (getattr(entry, "title", "") or "").strip()[:300],
        "summary": re.sub(r"<[^>]+>", " ", getattr(entry, "summary", "") or "")[:600].strip(),
        "source_url": link,
        "published_at": published.isoformat() if published else None,
        "age_days": age_days(published),
    }


def is_relevant(candidate: dict[str, Any]) -> bool:
    """Cheap pre-filter so the LLM only sees plausible items."""
    blob = f"{candidate.get('title', '')} {candidate.get('summary', '')}"
    return bool(RELEVANCE_TERMS.search(blob)) and bool(candidate.get("source_url"))


class TrendAgent(Agent):
    name = "وكيل الاتجاهات والبحث"
    role = "يكتشف تطورات التقنية، يتحقق من مصادرها، ويقيّم جدواها التعليمية قبل عرضها على المدير التنفيذي"
    skills = ("trend-jacking", "content-research-and-sourcing")
    task = "RESEARCH"

    def __init__(self, *args: Any, client: httpx.Client | None = None, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.client = client or httpx.Client(timeout=25.0, headers={"User-Agent": USER_AGENT,
                                                                   "Accept": "application/json"})

    # -- collection ---------------------------------------------------------
    def collect(self, *, max_items: int = 40) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        found += self._from_feeds()
        found += self._from_hn()
        found += self._from_github()

        seen: dict[str, dict[str, Any]] = {}
        for item in found:
            if not item.get("source_url"):
                continue
            key = url_key(item["source_url"])
            if key in seen or not is_relevant(item):
                continue
            item["key"] = key
            seen[key] = item
        ordered = sorted(seen.values(), key=lambda i: i.get("age_days") or 9999)
        stored = self._persist(ordered[:max_items])
        event("trend.collected", total=len(found), relevant=len(ordered), stored=len(stored))
        return stored

    def _from_feeds(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for source, url in FEEDS:
            try:
                resp = self.client.get(url)
                if resp.status_code >= 400:
                    continue
                parsed = feedparser.parse(resp.content)
                for entry in parsed.entries[:15]:
                    item = parse_entry(entry)
                    item["source"] = source
                    out.append(item)
            except httpx.HTTPError as exc:
                event("trend.feed_failed", source=source, error=str(exc)[:150])
        return out

    def _from_hn(self) -> list[dict[str, Any]]:
        try:
            resp = self.client.get(HN_URL)
            if resp.status_code >= 400:
                return []
            hits = resp.json().get("hits", [])
            return [
                {
                    "title": h.get("title", ""),
                    "summary": f"Hacker News · {h.get('points', 0)} points · {h.get('num_comments', 0)} comments",
                    "source_url": h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}",
                    "published_at": None,
                    "age_days": None,
                    "source": "Hacker News",
                }
                for h in hits
                if h.get("title")
            ]
        except (httpx.HTTPError, ValueError) as exc:
            event("trend.hn_failed", error=str(exc)[:150])
            return []

    def _from_github(self) -> list[dict[str, Any]]:
        import os

        date = (datetime.now(timezone.utc) - timedelta(days=14)).date().isoformat()
        headers = {"User-Agent": USER_AGENT}
        token = os.getenv("GITHUB_TOKEN")
        if token:
            headers["Authorization"] = f"Bearer {token}"
        try:
            resp = self.client.get(GITHUB_URL.format(date=date), headers=headers)
            if resp.status_code >= 400:
                return []
            return [
                {
                    "title": f"{r['full_name']} ★{r['stargazers_count']}",
                    "summary": (r.get("description") or "")[:400],
                    "source_url": r["html_url"],
                    "published_at": r.get("pushed_at"),
                    "age_days": None,
                    "source": "GitHub",
                }
                for r in resp.json().get("items", [])
            ]
        except (httpx.HTTPError, ValueError) as exc:
            event("trend.github_failed", error=str(exc)[:150])
            return []

    def _persist(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        stored = []
        for item in items:
            existing = self.db.one("SELECT id, status FROM trends WHERE source_url=?",
                                    (item["source_url"],))
            if existing:
                item["id"] = existing["id"]
                item["stored_status"] = existing["status"]
                stored.append(item)
                continue
            trend_id = f"TRD-{item['key'].upper()[:8]}"
            self.db.execute(
                "INSERT OR IGNORE INTO trends(id, title, source_url, published_at, status)"
                " VALUES(?,?,?,?, 'new')",
                (trend_id, item["title"][:300], item["source_url"], item["published_at"]),
            )
            item["id"] = trend_id
            item["stored_status"] = "new"
            stored.append(item)
        return [i for i in stored if i["stored_status"] == "new"]

    # -- judgement ----------------------------------------------------------
    def assess(self, item: dict[str, Any], *, threshold: int = 55) -> TrendAssessment:
        """Score one candidate. The verdict is recorded - popularity alone never wins."""
        assessment = self.ask(
            "قيّم فرصة المحتوى التالية لعلامة Saqr7 (تعليم تقني عملي بالعربية المصرية).\n"
            "التزم بالمصدر المذكور حرفياً ولا تخترع رابطًا أو تاريخًا.\n"
            "verified = CONFIRMED فقط إذا كان المصدر أولي ومباشراً (شركة/مطوّر/مستودع)، "
            "وإلا RUMOR.\n"
            f"العتبة: قرّر PURSUE فقط إذا كان content_potential و relevance معاً ≥ {threshold} "
            "ولا تعارض مع هوية العلامة.\n\n"
            f"العنوان: {item['title']}\nالمصدر: {item.get('source')}\n"
            f"الرابط: {item['source_url']}\nالتاريخ: {item.get('published_at')}\n"
            f"الملخص: {item['summary'][:700]}",
            TrendAssessment,
        )
        self.db.execute(
            "UPDATE trends SET verified=?, relevance=?, education=?, potential=?, summary=?, "
            "published_at=COALESCE(published_at, ?), status='evaluated' WHERE id=?",
            (assessment.verified, assessment.relevance, assessment.educational_value,
             assessment.content_potential, assessment.summary[:800],
             assessment.published_at, item["id"]),
        )
        return assessment

    def scan(self, *, assess_limit: int = 10) -> list[tuple[dict[str, Any], TrendAssessment]]:
        """collect + assess. Returns only PURSUE verdicts, best first."""
        candidates = self.collect()
        results: list[tuple[dict[str, Any], TrendAssessment]] = []
        for item in candidates[:assess_limit]:
            try:
                verdict = self.assess(item)
            except Exception as exc:  # one bad item must not kill the whole scan
                event("trend.assess_failed", id=item.get("id"), error=str(exc)[:200])
                continue
            if verdict.verdict == "PURSUE":
                results.append((item, verdict))
        results.sort(key=lambda pair: (pair[1].content_potential + pair[1].relevance), reverse=True)
        return results


def scan_without_network() -> dict[str, Any]:
    """Guard used by tests and by `/trend` when offline."""
    return {"sources": len(FEEDS), "mode": "network"}
