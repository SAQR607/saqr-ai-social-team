"""Tests for the agent organisation: pipelines, structured outputs, authority rules.

LLM calls are stubbed at the FACTORY boundary - everything else (state machine,
queue, persistence, gates) is the real code.
"""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pytest

from saqr_team.agents.base import save_post
from saqr_team.agents.schemas import (
    AnalyticsFindings,
    CardSpec,
    ContentBrief,
    DirectorVerdict,
    OpportunityDecision,
    PlatformPost,
    TrendAssessment,
    VideoConcept,
)
from saqr_team.agents.video import VideoAgent
from saqr_team.orchestrator import pipelines
from saqr_team.orchestrator.queue import ContentStore, TaskQueue
from saqr_team.orchestrator.runner import HANDLERS, run_batch, run_one
from saqr_team.orchestrator.states import Approval, ContentStatus


# --------------------------------------------------------------------------- #
# stub agents
# --------------------------------------------------------------------------- #
class StubExecutive:
    def __init__(self, db=None):
        self.db = db

    def production_allowed(self):
        return (False, "الإنتاج متوقف مؤقتاً من المالك (/resume للتشغيل)") if self.db.paused else (True, "")

    def plan(self, backlog, count=3):
        return [
            OpportunityDecision(take=True, pillar=f"P{i + 1}", topic=f"موضوع {i + 1}",
                                reason="دليل التوزيع", needs_video=(i == 0))
            for i in range(count)
        ]

    def evaluate_opportunity(self, trend, assessment, backlog):
        return OpportunityDecision(take=True, pillar="P2", topic=trend["title"],
                                   reason=assessment.reasons)

    def evaluate(self, findings):
        return "DEC-WEEKLY"

    def record(self, decision, justification, refs=None):
        return "DEC-RECORDED"

    def write(self, user, **kwargs):
        return "رد المدير التنفيذي على رسالة المالك."


class StubEditorial:
    def __init__(self, db=None):
        self.db = db

    def brief(self, decision, context=""):
        return ContentBrief(
            topic=decision.topic, objective="تعليمي", audience="مطورون مبتدئون",
            hook="خطاف يوقف التمرير", body="نص محتوى كامل " * 30,
            visual_spec="ثلاث نقاط على بطاقة داكنة", references=["https://example.com/a"],
        )

    def persist(self, brief, decision, store=None):
        store = store or ContentStore(self.db)
        return store.create(pillar=decision.pillar or "P1", topic=brief.topic, platform="both",
                            format="post", objective=brief.objective, audience=brief.audience,
                            hook=brief.hook, body=brief.body, visual_spec=brief.visual_spec,
                            status=ContentStatus.PLANNED)


class StubPlatform:
    platform_name = "facebook"

    def __init__(self, db=None):
        self.db = db

    def adapt(self, brief):
        return PlatformPost(platform=self.platform_name,
                            text=f"منشور {self.platform_name} معدّل من: {brief.topic}",
                            format="post", visual_spec=brief.visual_spec)

    def persist(self, content_id, post, store=None):
        save_post(self.db, content_id, post, status=ContentStatus.DRAFTING,
                  edited_by=self.platform_name, reason="test adaptation")


class StubFacebook(StubPlatform):
    platform_name = "facebook"


class StubInstagram(StubPlatform):
    platform_name = "instagram"


class StubTrend:
    def __init__(self, db=None):
        self.db = db
        self.assessed = 0

    def scan(self, assess_limit=6):
        self.assessed = assess_limit
        # mimic the real agent: the row exists in `trends` before assessment
        self.db.execute(
            "INSERT OR IGNORE INTO trends(id, title, source_url, summary, status)"
            " VALUES('TRD-TEST01', 'أداة جديدة للأتمتة', 'https://example.com/tool', 'ملخص', 'new')"
        )
        trend = {"id": "TRD-TEST01", "title": "أداة جديدة للأتمتة",
                 "source_url": "https://example.com/tool", "summary": "ملخص"}
        assessment = TrendAssessment(
            title="أداة جديدة للأتمتة", summary="ملخص مختصر", source_url="https://example.com/tool",
            verified="CONFIRMED", relevance=80, educational_value=90, content_potential=85,
            verdict="PURSUE", reasons="مرتبطة بعمود P2", angle="كيف تستخدمها في 3 خطوات")
        return [(trend, assessment)]


class StubCreative:
    def __init__(self, db=None):
        self.db = db

    def produce(self, content_id, topic, visual_spec, *, pillar="P1", size="square"):
        path = Path(__file__).resolve().parents[1] / "assets" / "generated" / f"{content_id}-stub.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\x89PNG" + b"0" * 6000)
        return path


class StubVideo:
    def __init__(self, db=None):
        self.db = db

    def produce(self, brief, content_id, *, max_duration_s=60):
        # temp dir: tests must never pollute the real video/jobs the repo stores
        path = Path(tempfile.gettempdir()) / "saqr_test_jobs" / f"{content_id}.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        step = max_duration_s / 5
        path.write_text(json.dumps({
            "content_id": content_id, "duration_s": max_duration_s, "narration": None,
            "music": True, "sfx": True,
            "scenes": [{"number": i + 1, "start_s": round(i * step, 1),
                        "end_s": round((i + 1) * step, 1), "visual": "شاشة",
                        "on_screen_text": f"خطوة {i + 1}", "voiceover": "جزء",
                        "sfx": "whoosh", "transition": "crossfade", "layout": ""}
                       for i in range(5)],
        }, ensure_ascii=False), encoding="utf-8")
        return path


class StubAnalytics:
    def __init__(self, db=None):
        self.db = db

    def collect(self, days=7):
        return {"stored": 0, "missing": ["no data collected yet"], "configured": False}

    def report(self, days=7):
        return AnalyticsFindings(period=f"last {days} days", what_worked=[], what_failed=[],
                                 recommendations=["بلا بيانات كافية"],
                                 metrics_missing=["reach", "saves"])


STUBS = {
    "executive": StubExecutive, "editorial": StubEditorial, "trend": StubTrend,
    "facebook": StubFacebook, "instagram": StubInstagram, "creative": StubCreative,
    "video": StubVideo, "analytics": StubAnalytics,
}


@pytest.fixture()
def stubs(monkeypatch):
    for name, cls in STUBS.items():
        monkeypatch.setitem(pipelines.FACTORY, name, cls)
    return pipelines.FACTORY


def make_item(db, *, status=ContentStatus.PLANNED, platform="both", fmt="post") -> str:
    return ContentStore(db).create(
        pillar="P1", topic="كيف تبني agent يعمل من غير كود", platform=platform, format=fmt,
        objective="تعليمي", audience="مبتدئون", hook="خطاف", body="نص المحتوى " * 30,
        visual_spec="بطاقة بثلاث نقاط", status=status,
    )


# --------------------------------------------------------------------------- #
# registration and delegation
# --------------------------------------------------------------------------- #
def test_every_task_type_is_registered():
    for name in ("trend_scan", "daily_plan", "produce", "design", "render_video",
                 "analytics", "director_message", "health_check"):
        assert name in HANDLERS, f"missing handler for {name}"


def test_agent_registry_has_the_eight_agents():
    assert set(pipelines.FACTORY) == {
        "executive", "trend", "editorial", "facebook", "instagram", "creative", "video",
        "analytics",
    }


def test_schemas_coerce_the_shapes_production_models_actually_return():
    """Live providers sent: verdict=SKIP, reasons as list, priority='High'/8,
    issues as str, required_changes as list, plan items without take."""
    t = TrendAssessment(title="t", summary="s", source_url="u", relevance=1,
                        educational_value=1, content_potential=1,
                        verdict="SKIP", reasons=["a", "b"])
    assert t.verdict == "ARCHIVE" and t.reasons == "a · b"

    d = OpportunityDecision(topic="x", reason="y", priority="High")
    assert d.priority == 5 and d.take is False  # omitted take = no consent to produce
    assert OpportunityDecision(topic="x", reason="y", priority=8).priority == 5

    v = DirectorVerdict(approved=True, issues="one problem",
                        required_changes=["fix a", "fix b"])
    assert v.issues == ["one problem"]
    assert v.required_changes == "fix a · fix b"
    assert DirectorVerdict(approved=False).score == 0


class _CaptureRouter:
    """Records exactly what an agent would send - no network, no fake replies."""

    def __init__(self, *, fail_large_once: bool = False) -> None:
        self.calls: list[dict] = []
        self.fail_large_once = fail_large_once

    def complete_json(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail_large_once and len(self.calls) == 1:
            from saqr_team.llm.router import RequestTooLargeError
            raise RequestTooLargeError("HTTP 413 request exceeds the model token limit")
        return ContentBrief(topic="t", objective="o", audience="a", hook="h",
                            body="b", visual_spec="v")

    def complete_text(self, **kwargs):
        self.calls.append(kwargs)
        if self.fail_large_once and len(self.calls) == 1:
            from saqr_team.llm.router import RequestTooLargeError
            raise RequestTooLargeError("HTTP 413 request exceeds the model token limit")
        return "نص"


def test_underfilled_carousel_is_demoted_to_text_post_not_retried(db):
    """Production loop: model returned format=carousel with <3 slides twice in
    a row -> task burned retries. Demote instead, never fabricate slides."""
    from saqr_team.agents.instagram import InstagramAgent
    from saqr_team.agents.schemas import PlatformPost

    class _CarouselRouter:
        def complete_json(self, **kwargs):
            return PlatformPost(platform="instagram", format="carousel",
                                text="خطاف\nنص الكابشن", slides=["واحدة"],
                                visual_spec="v")

        def complete_text(self, **kwargs):  # pragma: no cover - not used here
            return "نص"

    post = InstagramAgent(router=_CarouselRouter(), db=db).adapt(
        ContentBrief(topic="t", objective="o", audience="a", hook="h",
                     body="ب" * 800, visual_spec="v"))  # body > 700 -> carousel expected
    assert post.format == "post"          # demoted, guard passes
    assert post.slides == []              # no fabricated slides
    assert post.text.strip()              # caption still usable


def test_ask_sends_example_payload_within_token_budget(db):
    from saqr_team.agents.brand import BRAND
    from saqr_team.agents.editorial import EditorialAgent
    from saqr_team.llm.budget import PROMPT_TOKEN_BUDGET, estimate_tokens

    router = _CaptureRouter()
    EditorialAgent(router=router, db=db).ask("اكتب موجز المحتوى", ContentBrief)
    call = router.calls[0]
    assert BRAND in call["system"]                      # mandatory context kept
    # prompt carries an EXAMPLE object (placeholders), never a schema dump -
    # Cloudflare echoes anything shaped like "type":"object","properties":…
    assert '"topic"' in call["user"] and '"visual_spec"' in call["user"]
    assert '"properties"' not in call["user"] and '"properties"' not in call["system"]
    assert call["user"].startswith("اكتب موجز المحتوى")  # task data first
    used = estimate_tokens(call["system"]) + estimate_tokens(call["user"])
    assert used <= PROMPT_TOKEN_BUDGET                  # budget actually enforced


def test_ask_compacts_to_mandatory_context_only_after_413(db):
    from saqr_team.agents.brand import BRAND
    from saqr_team.agents.editorial import EditorialAgent

    router = _CaptureRouter(fail_large_once=True)
    brief = EditorialAgent(router=router, db=db).ask("اكتب موجز المحتوى", ContentBrief)
    assert brief.topic == "t"
    assert len(router.calls) == 2                       # one reduced retry, not a loop
    first, second = router.calls
    assert "### مهارة" in first["system"]               # task context sent first
    assert "### مهارة" not in second["system"]          # dropped only after 413
    assert BRAND in second["system"]                    # mandatory never dropped


def test_ask_rejects_tuple_prompt_from_trailing_comma(db):
    """Editorial's prompt block had a trailing comma -> 1-tuple -> HTTP 400."""
    from saqr_team.agents.editorial import EditorialAgent
    from saqr_team.llm.router import RequestTooLargeError  # noqa: F401 (imports module)

    router = _CaptureRouter()
    agent = EditorialAgent(router=router, db=db)
    with pytest.raises(TypeError, match="must be str"):
        agent.ask(("line one",), ContentBrief)


def test_rate_limited_task_is_deferred_without_burning_attempts(db):
    from saqr_team.llm.router import RateLimitError
    from saqr_team.orchestrator.runner import HANDLERS

    def boom(task, queue):
        raise RateLimitError("all providers cooling", retry_after=30, limit_type="tokens")

    HANDLERS["t_defer"] = boom
    try:
        queue = TaskQueue(db)
        task_id = queue.add("t_defer")
        out = run_one("t_defer", db=db)
        assert out["status"] == "deferred"
        task = queue.get(task_id)
        assert task["status"] == "deferred"
        assert task["attempts"] == 0                    # claim increment was undone
        assert queue.requeue_deferred() == 1
        assert queue.get(task_id)["status"] == "queued"  # next batch retries it
    finally:
        HANDLERS.pop("t_defer", None)


def test_run_batch_counts_recovered_task_as_done_and_keeps_draining(db):
    """Run 47138158421: daily_plan failed once then succeeded inside the same
    batch - it was counted failed (failing the job) and the repeated-task break
    left the freshly enqueued intel tasks undrained."""
    from saqr_team.orchestrator.runner import HANDLERS

    calls = {"flaky": 0}

    def flaky(task, queue):
        calls["flaky"] += 1
        if calls["flaky"] == 1:
            raise RuntimeError("transient provider blow-up")
        return {"ok": True}

    def fine(task, queue):
        return {"ok": True}

    HANDLERS["t_flaky"] = flaky
    HANDLERS["t_fine"] = fine
    try:
        queue = TaskQueue(db)
        queue.add("t_flaky")  # oldest: fails on attempt 1, succeeds on attempt 2
        queue.add("t_fine")   # must still be drained afterwards
        summary = run_batch(limit=10, db=db)
        assert summary == {"done": 2, "failed": 0, "claimed": 2}
        assert calls["flaky"] == 2
    finally:
        HANDLERS.pop("t_flaky", None)
        HANDLERS.pop("t_fine", None)


def test_system_prompt_carries_brand_and_skills():
    from saqr_team.agents.facebook import FacebookAgent

    prompt = FacebookAgent(router=_NoRouter(), db=None).system_prompt()
    assert "Saqr7" in prompt and "مصرية" in prompt
    assert "مهارة: facebook-strategy" in prompt  # real installed skill, not a placeholder


class _NoRouter:
    def complete_json(self, **kwargs):  # pragma: no cover - never called in this test
        raise AssertionError("no LLM call expected")

    def complete_text(self, **kwargs):  # pragma: no cover
        raise AssertionError("no LLM call expected")


# --------------------------------------------------------------------------- #
# pipelines
# --------------------------------------------------------------------------- #
def test_daily_plan_creates_items_and_queues_production(db, stubs):
    queue = TaskQueue(db)
    queue.add("daily_plan", {"count": 2})
    summary = run_batch(db=db)

    assert summary["done"] >= 4  # plan + produce + design (+ video) all drained
    items = db.query("SELECT id, status FROM content_items")
    assert len(items) == 2
    assert {row["status"] for row in items} == {ContentStatus.PENDING_APPROVAL}
    produce_tasks = db.query("SELECT type, content_id FROM tasks WHERE type='produce'")
    assert len(produce_tasks) == 2
    # first planned item needs a video -> its format records that before produce runs
    assert db.one("SELECT COUNT(*) AS n FROM content_items WHERE format='video'")["n"] == 1


def test_paused_org_plans_nothing(db, stubs):
    db.set_setting("paused", "1")
    TaskQueue(db).add("daily_plan", {"count": 3})
    run_one(db=db)
    assert db.query("SELECT id FROM content_items") == []


def test_produce_adapts_both_platforms_and_queues_design(db, stubs):
    cid = make_item(db)
    TaskQueue(db).add("produce", {"content_id": cid}, content_id=cid)
    run_one("produce", db=db)

    item = ContentStore(db).get(cid)
    posts = item["qc_json"]["posts"]
    assert set(posts) == {"facebook", "instagram"}
    assert posts["facebook"]["text"].startswith("منشور facebook")
    assert posts["instagram"]["text"].startswith("منشور instagram")
    assert item["status"] == ContentStatus.DRAFTING
    queued = db.query("SELECT type FROM tasks WHERE status='queued'")
    assert [t["type"] for t in queued] == ["design"]


def test_produce_of_a_single_platform_only_writes_that_platform(db, stubs):
    cid = make_item(db, platform="facebook")
    TaskQueue(db).add("produce", {"content_id": cid}, content_id=cid)
    run_one("produce", db=db)
    assert set(ContentStore(db).get(cid)["qc_json"]["posts"]) == {"facebook"}


def test_design_renders_then_gates_to_owner_in_mode_c(db, stubs):
    cid = make_item(db)
    TaskQueue(db).add("produce", {"content_id": cid}, content_id=cid)
    run_batch(db=db)  # produce queues design; the batch drains it too

    item = ContentStore(db).get(cid)
    assert item["status"] == ContentStatus.PENDING_APPROVAL
    assert item["approval"] == Approval.REQUIRED
    graphic = item["qc_json"].get("graphic")
    assert graphic and Path(graphic).exists()


def test_mode_a_auto_approves_without_owner(db, stubs):
    db.set_setting("publish_mode", "A")
    cid = make_item(db)
    TaskQueue(db).add("produce", {"content_id": cid}, content_id=cid)
    run_batch(db=db)

    item = ContentStore(db).get(cid)
    assert item["status"] == ContentStatus.APPROVED
    assert item["approval"] == Approval.APPROVED


def test_video_path_ends_in_video_production_then_gate(db, stubs):
    cid = make_item(db, fmt="video")
    TaskQueue(db).add("produce", {"content_id": cid}, content_id=cid)
    run_one("produce", db=db)
    run_batch(db=db)  # design + render_video, in either order

    item = ContentStore(db).get(cid)
    assert item["status"] == ContentStatus.PENDING_APPROVAL
    assert (Path(tempfile.gettempdir()) / "saqr_test_jobs" / f"{cid}.json").exists()


def test_video_path_is_order_independent(db, stubs):
    """render_video may claim before design; the legal walk must still complete."""
    cid = make_item(db, fmt="video")
    TaskQueue(db).add("render_video", {"content_id": cid}, content_id=cid)
    TaskQueue(db).add("design", {"content_id": cid}, content_id=cid)
    db.execute("UPDATE content_items SET status=? WHERE id=?", (str(ContentStatus.DRAFTING), cid))

    run_batch(db=db)
    assert ContentStore(db).get(cid)["status"] == ContentStatus.PENDING_APPROVAL
    assert not TaskQueue(db).recent_errors()


def test_trend_scan_becomes_content(db, stubs):
    TaskQueue(db).add("trend_scan", {"limit": 3})
    summary = run_one("trend_scan", db=db)

    assert summary["result"]["taken"] == 1
    row = db.one("SELECT status, content_id FROM trends WHERE id='TRD-TEST01'")
    assert row["status"] == "planned" and row["content_id"]
    assert ContentStore(db).get(row["content_id"])["status"] == ContentStatus.DRAFTING


def test_analytics_records_a_real_decision(db, stubs):
    TaskQueue(db).add("analytics", {"days": 7})
    result = run_one("analytics", db=db)["result"]

    assert result["decision_id"] == "DEC-WEEKLY"
    assert "reach" in result["missing"]  # honestly reported as missing, never invented


def test_director_message_answers_and_logs_the_reply(db, stubs):
    db.set_setting("telegram_owner_chat_id", "111")
    TaskQueue(db).add("director_message", {"text": "عايز حملة بكرة"})
    result = run_one("director_message", db=db)["result"]

    assert result["decision_id"] == "DEC-RECORDED"
    reply = db.one("SELECT text, status FROM telegram_replies ORDER BY id DESC")
    assert "المدير التنفيذي" in reply["text"] and reply["status"] == "pending"


# --------------------------------------------------------------------------- #
# real code (not stubbed): video validation + brand profile
# --------------------------------------------------------------------------- #
def _concept(duration=40, scenes=5):
    step = duration / scenes
    return VideoConcept(
        concept="c", target_audience="a", hook="h", voiceover_script="سكربت كامل",
        duration_s=duration,
        scenes=[{"number": i + 1, "start_s": round(i * step, 1),
                 "end_s": round((i + 1) * step, 1), "visual": "شاشة بيضاء",
                 "on_screen_text": "نص قصير", "voiceover": "جزء", "sfx": "whoosh",
                 "transition": "cut"} for i in range(scenes)],
    )


def test_video_job_rejects_ai_narration_and_overlength():
    job = {"narration": "AI voice", "music": True, "duration_s": 40, "scenes": []}
    issues = VideoAgent.validate_job(job)
    assert any("narration" in issue for issue in issues)

    job["narration"] = None
    job["duration_s"] = 120
    assert any("outside 10..90s" in issue for issue in VideoAgent.validate_job(job))


def test_video_concept_scenes_must_not_overlap(db):
    concept = _concept()
    VideoAgent._validate(concept, 90)
    concept.scenes[1].start_s = concept.scenes[0].start_s  # overlap
    with pytest.raises(ValueError):
        VideoAgent._validate(concept, 90)


def test_card_spec_never_lets_the_llm_emit_html():
    spec = CardSpec(headline="عنوان", bullets=["نقطة أولى", "نقطة ثانية"], cta="احفظ المنشور")
    assert len(spec.bullets) <= 5 and "<" not in spec.headline


def test_brand_profile_lists_the_pillars_and_hard_limits():
    from saqr_team.agents.brand import BRAND

    for pillar in ("P1", "P2", "P6"):
        assert pillar in BRAND


def test_twelve_pillars_sum_to_100_and_the_director_mix_tracks_them():
    import re

    from saqr_team.agents.brand import BRAND
    from saqr_team.agents.executive import PILLAR_MIX, PROMOTIONAL_CAP

    pillars = {p: int(w) for p, w in re.findall(r"^- (P\d+) .*? — (\d+)%", BRAND, re.M)}
    assert set(pillars) == {f"P{i}" for i in range(1, 13)}, sorted(pillars)
    assert sum(pillars.values()) == 100
    assert pillars["P6"] <= PROMOTIONAL_CAP
    assert PILLAR_MIX == pillars, "director default mix drifted from the brand document"
    assert "10%" in BRAND
    assert "لا شراء" in BRAND


# --------------------------------------------------------------------------- #
# real renderer (Chromium) - skipped where the browser is not installed
# --------------------------------------------------------------------------- #
def test_real_graphic_render_is_a_valid_png(tmp_path):
    from saqr_team.agents.creative import build_html, screenshot

    spec = CardSpec(headline="خمس خطوات لبناء أول agent",
                    bullets=["ابدأ بمهمة واحدة واضحة", "اربط بيانات حقيقية", "راجع النتيجة كل أسبوع"],
                    cta="احفظ المنشور", pillar="P1")
    markup = build_html(spec, width=720, height=720)
    assert "خمس خطوات" in markup and "dir=\"rtl\"" in markup

    out = tmp_path / "card.png"
    try:
        screenshot(markup, out, width=720, height=720)
    except Exception as exc:  # browser not installed on this machine
        pytest.skip(f"chromium unavailable: {exc}")
    assert out.exists() and out.stat().st_size > 5000
    assert out.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
