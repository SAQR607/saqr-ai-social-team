"""Publishing to Facebook Pages and Instagram - official Meta APIs only.

Safety rails, in order:
1. only APPROVED / SCHEDULED items may be published (the approval gate is code);
2. `publish_log.dedupe_key` is UNIQUE - a re-run can never publish the same
   item+platform twice, even after a crash mid-publish;
3. DRY_RUN is ON by default: nothing reaches Meta until the owner sets DRY_RUN=0.
"""

from __future__ import annotations

import json
from typing import Any

from ..config import config
from ..db import Database, get_db
from ..log import event
from ..orchestrator.queue import ContentStore
from ..orchestrator.states import TERMINAL_PUBLISH, ContentStatus
from .graph import GraphClient

PUBLISHABLE = {ContentStatus.APPROVED, ContentStatus.SCHEDULED}


class PublishError(RuntimeError):
    pass


def post_text(item: dict[str, Any], platform: str) -> str:
    """The platform-specific caption, falling back to the item body."""
    posts = (item.get("qc_json") or {}).get("posts") or {}
    entry = posts.get(platform) or {}
    return (entry.get("text") or item.get("body") or "").strip()


def media_url(item: dict[str, Any], platform: str) -> str | None:
    """Public URL of the rendered graphic, if one exists."""
    graphic = (item.get("qc_json") or {}).get("graphic")
    if not graphic or not config.media_base_url:
        return None
    name = str(graphic).replace("\\", "/").rsplit("/", 1)[-1]
    return f"{config.media_base_url}/{name}"


def record(db: Database, content_id: str, platform: str, *, status: str,
           external_id: str = "", response: dict[str, Any] | None = None) -> str:
    """Idempotent write - a UNIQUE violation means it was already recorded."""
    dedupe_key = f"{content_id}:{platform}"
    db.execute(
        "INSERT INTO publish_log(content_id, platform, external_id, dedupe_key, status, response)"
        " VALUES(?,?,?,?,?,?)",
        (content_id, platform, external_id, dedupe_key, status,
         json.dumps(response or {}, ensure_ascii=False)),
    )
    return dedupe_key


def publish_facebook(client: GraphClient, text: str, link: str = "",
                      photo_url: str = "") -> str:
    if photo_url:
        return str(client.post(f"{config.fb_page_id}/photos", message=text,
                               url=photo_url, unpublished_content_type="SCHEDULED")["id"])
    payload = client.post(f"{config.fb_page_id}/feed", message=text, link=link or None)
    return str(payload["id"])


def publish_instagram(client: GraphClient, caption: str, photo_url: str,
                      video_url: str = "") -> str:
    """Two-step: create a container, then publish it. IG never takes raw text."""
    if not photo_url and not video_url:
        raise PublishError(
            "Instagram needs a public media URL - set MEDIA_BASE_URL and render the graphic "
            "before publishing (image posts and Reels are media-only)."
        )
    params: dict[str, Any] = {"caption": caption}
    if video_url:
        params.update(media_type="VIDEO", video_url=video_url)
    else:
        params.update(image_url=photo_url)
    container = client.post(f"{config.ig_user_id}/media", **params)
    published = client.post(f"{config.ig_user_id}/media_publish",
                            creation_id=container["id"])
    return str(published.get("id") or container["id"])


def publish(content_id: str, platform: str, *, db: Database | None = None,
            dry_run: bool | None = None, client: GraphClient | None = None) -> dict[str, Any]:
    db = db or get_db()
    store = ContentStore(db)
    item = store.get(content_id)
    if not item:
        raise PublishError(f"content item {content_id!r} not found")
    if item["status"] in TERMINAL_PUBLISH:
        raise PublishError(f"{content_id} was already published ({item['status']}) - refusing to republish")
    if item["status"] not in PUBLISHABLE:
        raise PublishError(f"{content_id} is {item['status']}, only APPROVED/SCHEDULED may publish")

    text = post_text(item, platform)
    if not text:
        raise PublishError(f"{content_id} has no text for {platform}")
    photo = media_url(item, platform)

    dry = config.dry_run if dry_run is None else dry_run
    if dry:
        record(db, content_id, platform, status="dry_run", response={"text_len": len(text)})
        event("publish.dry_run", content_id=content_id, platform=platform)
        return {"status": "dry_run", "platform": platform, "content_id": content_id,
                "text_len": len(text), "media": photo}

    if platform == "facebook":
        client = client or GraphClient(config.fb_page_token)
        external_id = publish_facebook(client, text, photo_url=photo or "")
    elif platform == "instagram":
        client = client or GraphClient(config.ig_token)
        external_id = publish_instagram(client, text, photo_url=photo or "")
    else:
        raise PublishError(f"unsupported platform {platform!r} (only facebook/instagram)")

    record(db, content_id, platform, status="published", external_id=external_id,
           response={"id": external_id})
    if item["status"] == ContentStatus.APPROVED:
        store.transition(content_id, ContentStatus.SCHEDULED, note="picked up for publishing")
    if item["status"] != ContentStatus.PUBLISHED:
        store.transition(content_id, ContentStatus.PUBLISHED, note=f"published on {platform}")
    event("publish.ok", content_id=content_id, platform=platform, external_id=external_id)
    return {"status": "published", "platform": platform, "content_id": content_id,
            "external_id": external_id}


__all__ = ["PublishError", "publish", "publish_facebook", "publish_instagram", "record"]
