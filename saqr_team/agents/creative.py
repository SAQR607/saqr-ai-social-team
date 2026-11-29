"""Creative Studio - deterministic HTML/CSS -> PNG graphics.

No paid image-generation API: the same headless-Chromium technique the proven
video pipeline uses. Arabic renders correctly because the page is real RTL HTML.
"""

from __future__ import annotations

import html
import string
from pathlib import Path
from typing import Any

from ..log import event
from .base import Agent
from .schemas import CardSpec

TEMPLATES = Path(__file__).resolve().parents[2] / "assets" / "templates"
OUTPUT_DIR = Path(__file__).resolve().parents[2] / "assets" / "generated"

SIZES = {
    "square": (1080, 1080),
    "story": (1080, 1920),
    "banner": (1200, 630),
}


def _type_scale(width: int) -> dict[str, int]:
    """Single source of truth for type sizes, proportional to the canvas."""
    k = width / 1080
    return {
        "pad": round(64 * k),
        "gap": round(34 * k),
        "item_gap": round(20 * k),
        "fs_h1": round(72 * k),
        "fs_body": round(40 * k),
        "fs_brand": round(38 * k),
        "fs_small": round(30 * k),
    }


def build_html(spec: CardSpec, *, width: int = 1080, height: int = 1080) -> str:
    template = (TEMPLATES / "card.html").read_text(encoding="utf-8")
    bullets = "".join(
        f"<li>{html.escape(item.strip())}</li>" for item in spec.bullets[:5] if item.strip()
    )
    ctx: dict[str, Any] = {
        "width": width,
        "height": height,
        "pillar": html.escape(spec.pillar),
        "headline": html.escape(spec.headline),
        "bullets": bullets,
        "cta": html.escape(spec.cta),
        **_type_scale(width),
    }
    return string.Template(template).substitute(ctx)


def screenshot(markup: str, out_path: Path, *, width: int, height: int) -> Path:
    """Chromium headless render. Raises a clear error when Playwright is missing."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:  # pragma: no cover - environment dependent
        raise RuntimeError(
            "playwright is not installed: pip install playwright && playwright install chromium"
        ) from exc
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        try:
            page = browser.new_page(viewport={"width": width, "height": height},
                                    device_scale_factor=1)
            page.set_content(markup, wait_until="load")
            page.wait_for_timeout(120)  # let web fonts settle - avoids clipped Arabic glyphs
            page.screenshot(path=str(out_path), clip={"x": 0, "y": 0, "width": width, "height": height})
        finally:
            browser.close()
    return out_path


class CreativeStudio(Agent):
    name = "الاستوديو الإبداعي"
    role = "يحوّل المواصفات المرئية إلى جرافيك Saqr7 موحّد، واضح، ويدعم العربية RTL"
    skills = ("design-and-templates", "infographic-and-data-viz",
              "quote-cards-and-text-graphics")
    task = "STRUCTURED"

    def spec(self, topic: str, visual_spec: str, *, pillar: str = "P1") -> CardSpec:
        """Turn an editorial visual_spec into a layout the renderer can execute."""
        card = self.ask(
            "حوّل المواصفات المرئية إلى بطاقة جرافيك منفَّذة.\n"
            f"الموضوع: {topic}\nالمواصفات: {visual_spec}\n\n"
            "- headline: سطر رئيسي واحد (≤ 60 حرف) لا يكرر hook المنشور حرفياً.\n"
            "- bullets: 3 نقاط، كل نقطة ≤ 90 حرف، معلومة واحدة لكل نقطة، بلا ترقيم مزدوج.\n"
            "- cta: دعوة قصيرة أو نص فارغ.\n"
            "- pillar: العمود من P1..P12.",
            CardSpec,
            temperature=0.5,
        )
        card.bullets = card.bullets[:5]
        return card

    def render(self, card: CardSpec, out_name: str, *, size: str = "square") -> Path:
        if size not in SIZES:
            raise ValueError(f"unknown size {size!r}, expected one of {sorted(SIZES)}")
        width, height = SIZES[size]
        path = OUTPUT_DIR / f"{out_name}-{size}.png"
        screenshot(build_html(card, width=width, height=height), path, width=width, height=height)
        if not path.exists() or path.stat().st_size < 5000:
            raise RuntimeError(f"graphic render produced an empty file: {path}")
        event("creative.rendered", path=str(path), size=size, bytes=path.stat().st_size)
        return path

    def produce(self, content_id: str, topic: str, visual_spec: str,
                *, pillar: str = "P1", size: str = "square") -> Path:
        card = self.spec(topic, visual_spec, pillar=pillar)
        path = self.render(card, content_id, size=size)
        return path
