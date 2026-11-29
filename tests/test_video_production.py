"""Tests for the cloud video production pipeline: job validation -> film manifest.

No rendering happens here (rendering is GitHub Actions only, always).
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from saqr_team.agents.video import VideoAgent, pacing_issue

_spec = importlib.util.spec_from_file_location(
    "build_film", Path(__file__).resolve().parents[1] / "scripts" / "build_film.py"
)
build_film = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(build_film)


def load_audio_module():
    spec = importlib.util.spec_from_file_location(
        "audio", Path(__file__).resolve().parents[1] / "scripts" / "audio.py"
    )
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def make_job(**overrides) -> dict:
    scenes = [
        {"number": i + 1, "start_s": i * 10.0, "end_s": (i + 1) * 10.0,
         "visual": "مخطط", "on_screen_text": f"خطوة {i + 1} هنا",
         "voiceover": "تعليق", "sfx": "whoosh", "transition": "crossfade", "layout": ""}
        for i in range(5)
    ]
    job = {
        "content_id": "CNT-TEST-1", "mode": "preview", "duration_s": 50,
        "style": "hybrid", "narration": None, "music": True, "sfx": True,
        "scenes": scenes, "voiceover_script": "سكربت كامل بالعربية المصرية",
        "voiceover_cues": [],
    }
    job.update(overrides)
    return job


# --------------------------------------------------------------------------- #
# pacing helper
# --------------------------------------------------------------------------- #
def test_pacing_accepts_readable_text():
    # 7 visible chars -> 7/14 + 0.6 + 0.5 = 1.6s needed, 10s scene is fine
    assert pacing_issue("خطوة اتنين", 10.0) == ""


def test_pacing_rejects_text_that_cannot_be_read():
    long_text = "د" * 42  # 42 chars -> 42/14 + 1.1 = 4.1s needed
    assert pacing_issue(long_text, 3.0) != ""


# --------------------------------------------------------------------------- #
# job validation (VideoAgent.validate_job = workflow pre-flight)
# --------------------------------------------------------------------------- #
def test_valid_job_has_no_issues():
    assert VideoAgent.validate_job(make_job()) == []


def test_job_rejects_ai_narration_and_wrong_scene_count():
    job = make_job(narration="تعليق مولّد", scenes=make_job()["scenes"][:2])
    issues = VideoAgent.validate_job(job)
    assert any("narration" in i for i in issues)
    assert any("4..7 scenes" in i for i in issues)


def test_job_rejects_overlapping_scenes():
    job = make_job()
    job["scenes"][2]["start_s"] = 15.0  # inside scene 1's 10-20 window
    assert any("overlaps" in i for i in VideoAgent.validate_job(job))


def test_job_rejects_unreadable_on_screen_text():
    job = make_job()
    job["scenes"][1]["on_screen_text"] = "ط" * 45  # 45 chars -> 4.3s reading time
    job["scenes"][1]["end_s"] = 13.0               # scene shrinks to 3s
    assert any("scene 2" in i for i in VideoAgent.validate_job(job))


# --------------------------------------------------------------------------- #
# manifest generation
# --------------------------------------------------------------------------- #
def test_manifest_layouts_follow_hook_middle_outro():
    m = build_film.build_manifest(make_job())
    assert [s["module"] for s in m["scenes"]] == ["hook", "flow", "cards", "flow", "outro"]
    assert m["dur"] == 50 and m["fps"] == 30
    assert (m["width"], m["height"]) == (1080, 1920)


def test_manifest_text_windows_live_inside_their_scene():
    m = build_film.build_manifest(make_job())
    for e in m["texts"]:
        sc = m["scenes"][e["scene"] - 1]
        assert e["in"] >= sc["t0"] and e["out"] <= sc["t1"], e["id"]
        assert e["in"] < e["out"]


def test_manifest_boundaries_are_frame_exact():
    m = build_film.build_manifest(make_job(duration_s=50.333))
    for s in m["scenes"]:
        for edge in (s["t0"], s["t1"]):
            assert edge * m["fps"] == round(edge * m["fps"])


def test_manifest_rejects_bad_job():
    with pytest.raises(ValueError):
        build_film.build_manifest(make_job(duration_s=120))


def test_manifest_declared_layout_is_respected():
    job = make_job()
    job["scenes"][1]["layout"] = "cards"
    m = build_film.build_manifest(job)
    assert m["scenes"][1]["module"] == "cards"


def test_cli_writes_manifest(tmp_path, capsys):
    job_file = tmp_path / "job.json"
    out = tmp_path / "manifest.json"
    job_file.write_text(json.dumps(make_job(), ensure_ascii=False), encoding="utf-8")
    assert build_film.main(["--job", str(job_file), "--out", str(out)]) == 0
    manifest = json.loads(out.read_text(encoding="utf-8"))
    assert len(manifest["scenes"]) == 5
    assert "manifest ok" in capsys.readouterr().out


def test_cli_fails_loudly_on_invalid_job(tmp_path):
    job_file = tmp_path / "job.json"
    out = tmp_path / "manifest.json"
    job_file.write_text(json.dumps(make_job(narration="x")), encoding="utf-8")
    assert build_film.main(["--job", str(job_file), "--out", str(out)]) == 1
    assert not out.exists()


# --------------------------------------------------------------------------- #
# cloud dispatch (repository_dispatch -> video-production.yml)
# --------------------------------------------------------------------------- #
def test_dispatch_payload_carries_the_whole_job():
    from saqr_team.orchestrator.render import EVENT_TYPE, render_payload

    p = render_payload("CNT-1", {"scenes": [{"number": 1}]})
    assert p["event_type"] == EVENT_TYPE
    assert p["client_payload"] == {"content_id": "CNT-1", "job": {"scenes": [{"number": 1}]}}


def test_dispatch_without_token_or_repo_never_touches_the_network(monkeypatch):
    from saqr_team.config import config
    from saqr_team.orchestrator.render import dispatch_render

    monkeypatch.setattr(config, "gh_pat", None)
    assert dispatch_render("CNT-1", {}) == {"dispatched": False, "reason": "no_token"}

    monkeypatch.setattr(config, "gh_pat", "ghp_test")
    monkeypatch.delenv("GITHUB_REPOSITORY", raising=False)
    assert dispatch_render("CNT-1", {})["reason"] == "no_repo"


def test_dispatch_posts_the_payload_to_the_repo(monkeypatch):
    import httpx

    from saqr_team.config import config
    from saqr_team.orchestrator.render import dispatch_render

    monkeypatch.setattr(config, "gh_pat", "ghp_test")
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["path"] = request.url.path
        seen["body"] = json.loads(request.content)
        return httpx.Response(204)

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert dispatch_render("CNT-1", {"duration_s": 60}, repo="org/repo", client=client) == {"dispatched": True}
    assert seen["path"] == "/repos/org/repo/dispatches"
    assert seen["body"]["client_payload"]["content_id"] == "CNT-1"


# --------------------------------------------------------------------------- #
# audio (numpy stems; ffmpeg mix only where ffmpeg exists - CI)
# --------------------------------------------------------------------------- #
def test_audio_stems_match_the_job_exactly(tmp_path):
    import wave

    import numpy as np

    audio = load_audio_module()
    job = make_job()  # 5 scenes, 50 s
    music, sfx = audio.build_stems(job, tmp_path)
    for path, peak in ((music, audio.MUSIC_PEAK), (sfx, audio.SFX_PEAK)):
        with wave.open(str(path), "rb") as w:
            assert w.getframerate() == 48000 and w.getnchannels() == 2
            assert w.getnframes() == 50 * 48000  # exactly duration_s, no drift
            pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
        level = float(np.abs(pcm).max()) / 32767
        assert 0 < level <= peak + 0.01, (path.name, level)

    # a scene marked 'none' must stay silent there - the sfx stem is cue-driven
    job["scenes"][0]["sfx"] = "none"
    _, sfx2 = audio.build_stems(job, tmp_path / "s2")
    with wave.open(str(sfx2), "rb") as w:
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2")
    assert not pcm[: 10 * 48000].any()  # scene 1 = 0..10 s contributes nothing
