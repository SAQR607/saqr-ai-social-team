"""Meta publishing + insights, against a mocked Graph API (no network, no secrets)."""

from __future__ import annotations

import httpx
import pytest

from saqr_team.config import config
from saqr_team.orchestrator.queue import ContentStore, TaskQueue
from saqr_team.orchestrator.runner import run_batch, run_one
from saqr_team.orchestrator.states import ContentStatus
from saqr_team.platforms.graph import GraphClient, GraphError
from saqr_team.platforms.insights import collect_insights
from saqr_team.platforms.publish import PublishError, publish


@pytest.fixture()
def meta(monkeypatch):
    monkeypatch.setattr(config, "fb_page_id", "PAGE123")
    monkeypatch.setattr(config, "ig_user_id", "IG456")
    monkeypatch.setattr(config, "media_base_url", "https://raw.example/assets")
    monkeypatch.setattr(config, "dry_run", True)
    return config


def approved_item(db, *, platform="both", graphic=True) -> str:
    qc = {"graphic": "/x/card-square.png",
          "posts": {"facebook": {"text": "منشور فيسبوك", "format": "post", "visual_spec": "",
                                 "slides": [], "hashtags": []},
                    "instagram": {"text": "منشور إنستغرام #AI", "format": "carousel",
                                  "visual_spec": "", "slides": ["أ", "ب"], "hashtags": ["AI"]}}}
    if not graphic:
        qc.pop("graphic")
    cid = ContentStore(db).create(
        pillar="P1", topic="موضوع", platform=platform, format="post", objective="تعليمي",
        status=ContentStatus.APPROVED, qc_json=qc,
    )
    return cid


def mock_client(handler) -> GraphClient:
    transport = httpx.MockTransport(handler)
    return GraphClient("TESTTOKEN", client=httpx.Client(transport=transport))


def test_fb_page_token_exchanges_user_token(monkeypatch):
    """Stored user token -> Page token via /me/accounts; any failure falls back."""
    from saqr_team.platforms.graph import fb_page_token

    monkeypatch.setattr(config, "fb_page_id", "PAGE123")
    monkeypatch.setattr(config, "fb_page_token", "USERTOKEN")

    def ok(req: httpx.Request) -> httpx.Response:
        assert "me/accounts" in str(req.url)
        return httpx.Response(200, json={"data": [
            {"id": "OTHER", "access_token": "OTHERTOK"},
            {"id": "PAGE123", "access_token": "PAGETOKEN"}]})

    tok = fb_page_token(client=httpx.Client(transport=httpx.MockTransport(ok)))
    assert tok == "PAGETOKEN"

    def boom(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": 190, "message": "bad"}})

    http = httpx.Client(transport=httpx.MockTransport(boom))
    # exchange unavailable -> the stored token is used unchanged (verify reports it)
    assert fb_page_token(client=http) == "USERTOKEN"
    # no stored token -> no exchange attempt at all
    monkeypatch.setattr(config, "fb_page_token", "")
    assert fb_page_token(client=http) == ""


# --------------------------------------------------------------------------- #
# safety rails
# --------------------------------------------------------------------------- #
def test_dry_run_records_without_touching_meta(db, meta):
    calls: list[str] = []
    client = mock_client(lambda req: calls.append(str(req.url)) or httpx.Response(200, json={"id": "x"}))

    cid = approved_item(db)
    result = publish(cid, "facebook", db=db, client=client)

    assert result["status"] == "dry_run" and not calls  # nothing was sent
    row = db.one("SELECT status FROM publish_log WHERE content_id=?", (cid,))
    assert row["status"] == "dry_run"
    assert ContentStore(db).get(cid)["status"] == ContentStatus.APPROVED  # unchanged


def test_unapproved_item_never_publishes(db, meta):
    cid = ContentStore(db).create(pillar="P1", topic="t", platform="facebook", format="post",
                                  objective="o", status=ContentStatus.DRAFTING)
    with pytest.raises(PublishError, match="APPROVED/SCHEDULED"):
        publish(cid, "facebook", db=db, dry_run=True)


def test_published_item_is_never_published_again(db, meta):
    cid = approved_item(db)
    publish(cid, "facebook", db=db, dry_run=True)
    db.execute("UPDATE content_items SET status=? WHERE id=?", (str(ContentStatus.PUBLISHED), cid))
    with pytest.raises(PublishError, match="already published"):
        publish(cid, "facebook", db=db, dry_run=True)


def test_missing_media_url_is_refused_not_invented(db, meta):
    cid = approved_item(db, graphic=False)
    meta.media_base_url = ""  # no public host configured yet
    with pytest.raises(PublishError, match="MEDIA_BASE_URL"):
        publish(cid, "instagram", db=db, dry_run=False, client=mock_client(
            lambda req: httpx.Response(200, json={"id": "x"})))


# --------------------------------------------------------------------------- #
# real calls against a mocked Graph API
# --------------------------------------------------------------------------- #
def body_params(request: httpx.Request) -> dict[str, str]:
    from urllib.parse import parse_qsl

    return dict(parse_qsl(request.content.decode() or ""))


def test_facebook_photo_post_records_the_external_id(db, meta):
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen.update(body_params(request))
        assert request.url.params.get("access_token") == "TESTTOKEN"
        return httpx.Response(200, json={"id": "PAGE123_999"})

    cid = approved_item(db)
    result = publish(cid, "facebook", db=db, dry_run=False, client=mock_client(handler))

    assert result["external_id"] == "PAGE123_999"
    assert seen["path"].endswith("/PAGE123/photos")  # graphic exists -> photo endpoint
    assert seen["message"] == "منشور فيسبوك"
    assert seen["url"] == "https://raw.example/assets/card-square.png"
    row = db.one("SELECT external_id, status FROM publish_log WHERE content_id=?", (cid,))
    assert row == {"external_id": "PAGE123_999", "status": "published"}
    assert ContentStore(db).get(cid)["status"] == ContentStatus.PUBLISHED


def test_facebook_text_only_post_uses_the_feed_endpoint(db, meta):
    seen: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen.update(body_params(request))
        return httpx.Response(200, json={"id": "PAGE123_111"})

    cid = approved_item(db, graphic=False)
    publish(cid, "facebook", db=db, dry_run=False, client=mock_client(handler))
    assert seen["path"].endswith("/PAGE123/feed")
    assert seen["message"] == "منشور فيسبوك"


def test_instagram_uses_the_container_then_publish_step(db, meta):
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path.endswith("/media_publish"):
            return httpx.Response(200, json={"id": "IGMEDIA1"})
        return httpx.Response(200, json={"id": "IGCONT1"})

    cid = approved_item(db, platform="instagram")
    result = publish(cid, "instagram", db=db, dry_run=False, client=mock_client(handler))

    assert result["external_id"] == "IGMEDIA1"
    assert paths[-2].endswith("/IG456/media") and paths[-1].endswith("/IG456/media_publish")


def test_instagram_photo_url_is_sent(db, meta):
    captured: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured.update(body_params(request))
        return httpx.Response(200, json={"id": "C1"})

    cid = approved_item(db, platform="instagram")
    publish(cid, "instagram", db=db, dry_run=False, client=mock_client(handler))
    assert captured["image_url"] == "https://raw.example/assets/card-square.png"
    assert "منشور إنستغرام" in captured["caption"]

def test_graph_errors_surface_with_the_meta_message(db, meta):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": 100, "message": "Invalid token"}})

    cid = approved_item(db)
    with pytest.raises(GraphError, match="Invalid token"):
        publish(cid, "facebook", db=db, dry_run=False, client=mock_client(handler))
    # the item must stay publishable after a failure - nothing was consumed
    assert ContentStore(db).get(cid)["status"] == ContentStatus.APPROVED


# --------------------------------------------------------------------------- #
# insights
# --------------------------------------------------------------------------- #
def test_insights_read_only_what_meta_returns(db, meta):
    publish(approved_item(db), "facebook", db=db, dry_run=True)
    db.execute("UPDATE publish_log SET status='published', external_id='POST1'")

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path.endswith("/POST1/insights"):
            return httpx.Response(200, json={"data": [
                {"name": "post_media_view", "values": [{"value": 1200}]},
                {"name": "post_clicks", "values": [{"value": 7}]},
            ]})
        if "PAGE123" in path:
            # Meta only answers the metric/period combination it still accepts
            assert "metric=page_follows" in str(request.url)
            assert "period=day" in str(request.url)
            return httpx.Response(200, json={"data": [{"name": "page_follows",
                                                       "values": [{"value": 512}]}]})
        return httpx.Response(404, json={"error": {"code": 100, "message": "nope"}})

    rows = collect_insights(db=db, page=mock_client(handler),
                            ig=mock_client(lambda r: httpx.Response(200, json={"data": []})))

    metrics = {r["metric"]: r["value"] for r in rows if r["content_id"]}
    assert metrics["post_media_view"] == 1200
    assert "post_total_media_view_unique" not in metrics  # Meta did not return it -> absent
    assert any(r["metric"] == "page_follows" and r["value"] == 512 for r in rows)


def test_insights_without_published_posts_returns_nothing(db, meta):
    rows = collect_insights(db=db, page=mock_client(
        lambda r: httpx.Response(200, json={"data": []})))
    assert rows == []


# --------------------------------------------------------------------------- #
# pipeline handler
# --------------------------------------------------------------------------- #
def test_publish_pipeline_handler_runs_in_dry_run(db, meta, monkeypatch):

    cid = approved_item(db)
    TaskQueue(db).add("publish", {"content_id": cid}, content_id=cid)
    result = run_one("publish", db=db)["result"]

    assert result["results"][0]["status"] == "dry_run"
    assert db.one("SELECT COUNT(*) AS n FROM publish_log WHERE status='dry_run'")["n"] == 2


def test_publish_pipeline_refuses_without_crashing(db, meta):
    cid = ContentStore(db).create(pillar="P1", topic="t", platform="facebook", format="post",
                                  objective="o", status=ContentStatus.IDEA)
    TaskQueue(db).add("publish", {"content_id": cid}, content_id=cid)
    summary = run_batch(db=db)

    assert summary["failed"] == 0  # the refusal is reported, not retried forever
    outcome = db.one("SELECT status FROM tasks WHERE type='publish'")
    assert outcome["status"] == "done"


def test_pipeline_registry_includes_publish():
    import saqr_team.orchestrator.pipelines  # noqa: F401 - registers every handler
    from saqr_team.orchestrator.runner import HANDLERS

    assert {"publish", "analytics", "daily_plan"} <= set(HANDLERS)
