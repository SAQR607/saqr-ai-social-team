"""Export / restore the organization's persistent memory (the DB is the source of truth).

    python scripts/memory.py export  --out memory-export.json
    python scripts/memory.py restore --file memory-export.json

Restore is idempotent (INSERT OR IGNORE): rows already present are never
duplicated and original messages are never overwritten. The export contains
organizational memory only - conversations, summaries, agent and strategic
memory, task history, usage counters - never credentials (every value was
scrubbed on the way in).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # repo root -> saqr_team importable

from saqr_team.db import get_db  # noqa: E402
from saqr_team.memory import MEMORY_TABLES, export_memory, restore_memory  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)
    ex = sub.add_parser("export")
    ex.add_argument("--out", required=True)
    re = sub.add_parser("restore")
    re.add_argument("--file", required=True)
    a = ap.parse_args(argv)

    db = get_db()
    db.migrate()
    if a.cmd == "export":
        data = export_memory(db)
        Path(a.out).write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        counts = {t: len(data["tables"][t]) for t in MEMORY_TABLES}
        print(f"exported to {a.out}: {counts}")
        return 0

    data = json.loads(Path(a.file).read_text(encoding="utf-8"))
    counts = restore_memory(db, data)
    print(f"restored: {counts}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
