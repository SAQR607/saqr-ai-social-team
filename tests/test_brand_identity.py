"""Guard: every surface must speak the official 7-colour Saqr7 palette.

A hex literal outside the palette in a template/design file means someone rebranded
the organisation by accident (this actually happened once: card.html shipped green).
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HEX = re.compile(r"#([0-9A-Fa-f]{6})\b")

# docs/BRAND_VISUAL_IDENTITY.md - the single source of truth
BRAND_HEX = {"05080F", "0A1224", "171E2C", "EEF2F6", "6B7D9C", "E1A714", "F4BD39", "000000"}
# logo-only gold range (content brief 7.4) - allowed in brand.py's explanation only
LOGO_RANGE = {"C08820", "F0C048"}


def hexes(path: Path) -> set[str]:
    return {m.upper() for m in HEX.findall(path.read_text(encoding="utf-8"))}


def test_card_template_uses_only_the_brand_palette():
    stray = hexes(ROOT / "assets" / "templates" / "card.html") - {c.upper() for c in BRAND_HEX}
    assert not stray, f"card.html uses off-brand colours: {sorted(stray)}"


def test_video_tokens_use_only_the_brand_palette():
    stray = hexes(ROOT / "video" / "project" / "src" / "design" / "tokens.js") - \
        {c.upper() for c in BRAND_HEX}
    assert not stray, f"video tokens use off-brand colours: {sorted(stray)}"


def test_brand_profile_states_the_palette_and_the_hard_visual_rules():
    from saqr_team.agents.brand import BRAND

    for colour in BRAND_HEX - {"000000"}:  # black is shadow-only, not part of the 7
        assert f"#{colour}" in BRAND, f"BRAND does not mention {colour}"
    for rule in ("لا شعار كبير", "لا ماسكوت", "1–3 كلمات"):
        assert rule in BRAND, f"BRAND is missing visual rule: {rule}"


def test_design_system_doc_lists_every_colour():
    doc = (ROOT / "docs" / "BRAND_VISUAL_IDENTITY.md").read_text(encoding="utf-8")
    for colour in BRAND_HEX - {"000000"}:
        assert f"`#{colour}`" in doc
    stray = hexes(ROOT / "docs" / "BRAND_VISUAL_IDENTITY.md") - \
        {c.upper() for c in BRAND_HEX | LOGO_RANGE}
    assert not stray, f"doc mentions off-brand colours: {sorted(stray)}"
