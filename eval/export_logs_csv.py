"""Export extracted inspector logs as a CSV in Dev's inspector_log columns (engine.load_inspector_log).

    python -m eval.export_logs_csv                         # fixtures/azure/logs -> handoff/inspector_logs_extracted.csv
    python -m eval.export_logs_csv <raw_dir> <out.csv>

Reads the saved Azure responses for imgs/IDL-*.png and parses them: this is what the AI
read off the log images, not the source workbook. One row per Materials Received line.
Refuses to export if any field still needs review or a required cell is empty, so nothing
unchecked reaches the rules engine.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from extraction.logs import INSPECTOR_LOG_COLUMNS, AdiLogExtractor, to_inspector_rows  # noqa: E402


def rows(raw_dir: Path) -> list[dict]:
    ex, out = AdiLogExtractor(), []
    for raw_path in sorted(raw_dir.glob("IDL-*.raw.json")):
        log = ex.parse(json.loads(raw_path.read_text(encoding="utf-8")), raw_path.name.split(".")[0] + ".png")
        if log.warnings:
            raise ValueError(f"{raw_path.name}: {'; '.join(log.warnings)}")
        flagged = [n for n in ("report_no", "log_date") if getattr(log, n).needs_review] + \
                  [f"row {i} {k}" for i, row in enumerate(log.materials, 1) for k, f in row.items() if f.needs_review]
        if flagged:
            raise ValueError(f"{raw_path.name}: needs review first: {', '.join(flagged)}")
        out += to_inspector_rows(log)
    return out


def main(argv=None) -> None:
    args = argv or sys.argv[1:]
    raw_dir = Path(args[0]) if args else ROOT / "fixtures" / "azure" / "logs"
    out_path = Path(args[1]) if len(args) > 1 else ROOT / "handoff" / "inspector_logs_extracted.csv"
    data = rows(raw_dir)
    if not data:   # never replace the handoff file with an empty one
        sys.exit(f"no saved log responses in {raw_dir}; nothing written")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=INSPECTOR_LOG_COLUMNS)
        w.writeheader()
        w.writerows(data)
    print(f"{len(data)} log rows -> {out_path}")


if __name__ == "__main__":
    main()
