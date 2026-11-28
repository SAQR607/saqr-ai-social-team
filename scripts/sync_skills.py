"""One-off: copy the selected MIT skills from social-media-skills/skills into
.opencode/skills/ so both OpenCode and the runtime can use them. Re-run freely."""

from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

BASE = "https://raw.githubusercontent.com/social-media-skills/skills/main/skills"
DEST = Path(__file__).resolve().parents[1] / ".opencode" / "skills"

SELECTED = [
    # brand & strategy
    "brand-profile", "writing-style-and-tone", "content-pillars", "content-calendar",
    "social-strategy", "audience-research", "competitor-analysis", "goals-and-kpis",
    # platform
    "facebook-strategy", "instagram-growth",
    # editorial
    "hook-writer", "caption-writer", "carousel-writer", "educational-content-and-how-to",
    "listicle-and-roundup", "storytelling-and-narrative", "interactive-content",
    "content-research-and-sourcing", "platform-specs-and-validation", "hashtag-strategy",
    "social-seo", "cross-platform-repurposing", "content-recycling",
    # production
    "reels-script", "short-form-video-script", "scripting-and-storyboarding",
    "infographic-and-data-viz", "quote-cards-and-text-graphics", "design-and-templates",
    # intelligence & measurement
    "trend-jacking", "analytics-and-reporting", "content-audit",
]


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "saqr-skill-sync"})
    with urllib.request.urlopen(req, timeout=30) as res:
        return res.read()


def main() -> int:
    ok, failed = 0, []
    for name in SELECTED:
        target = DEST / name / "SKILL.md"
        if target.exists() and target.stat().st_size > 500:
            ok += 1
            continue
        try:
            body = fetch(f"{BASE}/{name}/SKILL.md")
        except Exception as exc:  # noqa: BLE001 - report and continue
            failed.append(f"{name}: {exc}")
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        ok += 1
    print(f"skills ready: {ok}/{len(SELECTED)}")
    for item in failed:
        print(f"FAILED {item}", file=sys.stderr)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
