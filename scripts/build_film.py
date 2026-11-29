"""Build the film manifest (single source of truth for the renderer) from a production job.

Run by `.github/workflows/video-production.yml` BEFORE any rendering minute is spent:
a broken job fails here in seconds, not after 30 minutes of screenshots.

    python scripts/build_film.py --job job.json --out video/project/src/manifest.json

Exit code != 0 with a printed issue list when the job cannot be rendered.
The job JSON carries the script and storyboard produced by the Video Agent; this
script never invents content - it only validates and lays it out.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root -> saqr_team importable

from saqr_team.agents.video import VideoAgent, pacing_issue  # noqa: E402

FPS = 30
WIDTH, HEIGHT = 1080, 1920
SAFE = [90, 260, 990, 1600]
CROSSFADE = 0.2
TEXT_IN_OFFSET = 0.4
TEXT_OUT_OFFSET = 0.1
# title zone: every on-screen text lives here (scenes draw graphics below it)
TITLE_BOX = [90, 300, 990, 470]


def _round_frame(t: float) -> float:
    """Snap a boundary to a whole frame so segmented renders join frame-exact."""
    return round(round(t * FPS) / FPS, 6)


def _title_size(text: str) -> int:
    n = len(text)
    return 88 if n <= 16 else (64 if n <= 34 else 52)


def _layout_for(index: int, total: int, declared: str) -> str:
    if declared:
        return declared
    if index == 0:
        return "hook"
    if index == total - 1:
        return "outro"
    return "flow" if index % 2 else "cards"


def build_manifest(job: dict) -> dict:
    issues = VideoAgent.validate_job(job)
    if issues:
        raise ValueError("; ".join(issues))

    scenes_raw = sorted(job["scenes"], key=lambda s: float(s["start_s"]))
    dur = _round_frame(float(job["duration_s"]))
    scenes, texts = [], []
    for i, s in enumerate(scenes_raw):
        t0, t1 = _round_frame(float(s["start_s"])), _round_frame(float(s["end_s"]))
        if i and t0 != scenes[-1]["t1"]:
            raise ValueError(f"scene {s['number']} does not start where the previous one ends")
        number = i + 1
        scenes.append({"id": number, "t0": t0, "t1": t1,
                       "module": _layout_for(i, len(scenes_raw), str(s.get("layout", "")))})
        text = str(s.get("on_screen_text", "")).strip()
        if not text:
            continue
        issue = pacing_issue(text, t1 - t0)
        if issue:
            raise ValueError(f"scene {number}: {issue}")
        texts.append({
            "id": f"s{number}_t", "scene": number, "text": text,
            "runs": [{"s": text}],
            "box": list(TITLE_BOX),
            "in": round(t0 + TEXT_IN_OFFSET, 6), "out": round(t1 - TEXT_OUT_OFFSET, 6),
            "role": "ar-display", "size": _title_size(text),
        })

    return {
        "dur": dur, "fps": FPS, "width": WIDTH, "height": HEIGHT,
        "safe": list(SAFE), "crossfade": CROSSFADE,
        "scenes": scenes, "texts": texts,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--job", required=True, help="production job JSON (Video Agent output)")
    ap.add_argument("--out", required=True, help="manifest.json to write")
    args = ap.parse_args(argv)

    job = json.loads(Path(args.job).read_text(encoding="utf-8"))
    try:
        manifest = build_manifest(job)
    except ValueError as exc:
        print(f"::error::job {job.get('content_id', '?')} rejected: {exc}", file=sys.stderr)
        return 1

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"manifest ok: {len(manifest['scenes'])} scenes, {manifest['dur']}s, "
          f"{len(manifest['texts'])} on-screen texts")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
