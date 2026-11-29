"""Record a completed cloud render on the content item - best effort, never fails the run.

    python scripts/render_status.py --content-id CNT-x --artifact <name> --run-url <url>

Merges {render: {...}} into content_items.qc_json so quality-check and the Telegram
review can find the delivered file. No DB configured (no DB_URL), a missing item or
any error prints a line and exits 0: the artifact and release are already uploaded,
so a lost status must not turn a successful render red.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from saqr_team.db import Database  # noqa: E402


def record(content_id: str, render: dict, *, url: str | None = None, token: str | None = None) -> bool:
    db = Database(url, token)
    row = db.one("SELECT qc_json FROM content_items WHERE id = ?", (content_id,))
    if not row:
        print(f"content item {content_id} not found - render recorded nowhere")
        return False
    qc = json.loads(row["qc_json"] or "{}")
    qc["render"] = render
    db.execute("UPDATE content_items SET qc_json = ?, updated_at = datetime('now') WHERE id = ?",
               (json.dumps(qc, ensure_ascii=False), content_id))
    return True


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--content-id", required=True)
    ap.add_argument("--artifact", required=True)
    ap.add_argument("--run-url", default="")
    ap.add_argument("--duration-s", type=float, default=0)
    a = ap.parse_args(argv)

    if not os.getenv("DB_URL"):
        print("DB_URL not set - skipping render status (artifact + release still stand)")
        return 0
    try:
        ok = record(a.content_id, {
            "artifact": a.artifact,
            "run_url": a.run_url,
            "duration_s": a.duration_s,
            "workflow": "video-production.yml",
        }, token=os.getenv("DB_AUTH_TOKEN") or None)
        print("render recorded" if ok else "render status skipped")
    except Exception as exc:  # noqa: BLE001 - status must never fail a successful render
        print(f"render status skipped: {exc}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
