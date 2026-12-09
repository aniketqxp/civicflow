"""Export saved ticket extractions as a CSV that Dev can feed to engine.submit_ticket().

    python -m eval.export_tickets_csv runs/20261202T075028Z handoff/tickets_extracted.csv

Reads <run>/adi-layout/*.extraction.json (what Azure DI actually read, after normalizing),
not the ground truth. One row per ticket line, columns named the way submit_ticket() wants
them. Uses the normalized value when there is one, otherwise the raw text, same as
extraction/to_rules.py.
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

COLUMNS = ["ticket_id", "line_no", "po_ref", "material", "quantity", "unit", "delivery_date", "source_file"]
FIELD_MAP = {"source_ticket_id": "ticket_id", "po_number": "po_ref", "item": "material",
             "quantity": "quantity", "unit": "unit", "date": "delivery_date"}


def rows(run_dir: Path) -> list[dict]:
    out = []
    for f in sorted((run_dir / "adi-layout").glob("*.extraction.json")):
        res = json.loads(f.read_text(encoding="utf-8"))
        for line in res["lines"]:
            row = {"line_no": line["line_no"], "source_file": Path(res["source_file"]).name}
            for ours, theirs in FIELD_MAP.items():
                fld = line.get(ours) or {}
                v = fld.get("value") if fld.get("value") is not None else fld.get("raw")
                if v is None or str(v).strip() == "":
                    raise ValueError(f"{f.name} line {line['line_no']}: {ours} is missing")
                row[theirs] = v
            out.append(row)
    return out


def main(argv=None) -> None:
    run_dir, out_path = (Path(a) for a in (argv or sys.argv[1:]))
    data = rows(run_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(data)
    print(f"{len(data)} ticket lines -> {out_path}")


if __name__ == "__main__":
    main()
