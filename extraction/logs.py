"""Inspector daily log extraction (Kevin's item #8). A separate document type, not a ticket field.

The layout follows Dev's inspector log template (ground_truth_logs/inspector_logs.xlsx):
  header:               Report No., Date, Project no., Inspector (+ other fields we don't need yet)
  Contractor Resources: Type | Trade / equipment | Count | Status
  Materials Received:   Time | Entry type | Ticket No. | Supplier | Material | PO line | Qty | Unit |
                        Inspected? | Remarks          <- the table rule 7 reads
Site Conditions and Work Completed are on the form but not extracted: nothing downstream uses them.

Labels are matched by synonyms, the same way tickets are. Every field keeps raw / value /
confidence / location and is flagged below the confidence threshold, exactly like ticket
fields. Cells that are allowed to be blank (Time on a daily total, Status, Remarks) are not
flagged when empty. The AI never decides: rule 7 (log vs ticket) belongs to the rules engine.

to_inspector_rows() turns a log into rows in Dev's inspector_log columns. Uses the same
prebuilt-layout call as tickets; parse() is pure, so saved responses re-run offline.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import normalize
from .adi import _analyze, _cell_grid, _WordIndex, label_rank
from .base import Extractor, make_field, now_iso
from .schema import Field

LOG_SCHEMA_VERSION = "2.0"

HEADER_LABELS = {
    "report_no": ["report no", "report number", "report", "log no", "log number"],
    "log_date": ["date", "log date", "report date"],
    "project_no": ["project no", "project number", "job no", "job number"],
    "inspector": ["inspector", "inspector name", "site inspector"],
}
RESOURCE_COLUMNS = {
    "type": ["type", "resource type"],
    "name": ["trade equipment", "trade equipment company", "trade", "equipment", "description"],
    "count": ["count", "headcount", "number", "no"],
    "status": ["status"],
}
MATERIAL_COLUMNS = {
    "log_time": ["time", "time received"],
    "entry_type": ["entry type", "entry"],
    "ticket_nos": ["ticket no", "ticket nos", "ticket no s", "ticket number", "ticket numbers", "ticket"],
    "supplier": ["supplier", "supplier name", "vendor"],
    "material": ["material", "item"],
    "po_line": ["po line", "contract item po line", "po", "po no", "po number"],
    "qty": ["qty", "quantity", "qty received"],
    "unit": ["unit", "units", "uom"],
    "inspected": ["inspected?", "inspected"],
    "remarks": ["remarks", "remarks comments", "comments"],
}
OPTIONAL = {"log_time", "remarks", "status"}   # blank is a valid answer for these cells

# Dev's inspector_log table columns (engine.py, load_inspector_log), in order.
INSPECTOR_LOG_COLUMNS = ["report_no", "log_date", "log_time", "entry_type", "ticket_nos", "supplier",
                         "material", "po_line", "qty", "unit", "inspected", "remarks"]


def _choice(*options):
    """Value must be one of the template's dropdown options (case folded to the option's spelling)."""
    lookup = {o.lower(): o for o in options}

    def norm(raw):
        s = normalize.clean_text(raw)
        if not s:
            return None, "empty"
        hit = lookup.get(s.lower().rstrip("."))
        return (hit, None) if hit else (s, f"not one of: {', '.join(options)}")
    return norm


def _time(raw):
    s = normalize.clean_text(raw)
    if not s:
        return None, "empty"
    m = re.fullmatch(r"(\d{1,2})[:.](\d{2})", s)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return s, "not a HH:MM time"
    return f"{int(m.group(1)):02d}:{m.group(2)}", None


def _ticket_list(raw):
    """'DT-505, DT-510,DT-511' -> 'DT-505, DT-510, DT-511' (the separator Dev's engine splits on)."""
    parts = [normalize.ref_id(p)[0] for p in re.split(r"[,;\n]", raw or "")]
    parts = [p for p in parts if p]
    return (", ".join(parts), None) if parts else (None, "empty")


def _whole_number(raw):
    value, problem = normalize.quantity(raw)
    if value is not None and not isinstance(value, int):
        problem = problem or "count is not a whole number"
    return value, problem


NORMALIZERS = {
    "report_no": normalize.ref_id, "log_date": normalize.iso_date,
    "project_no": normalize.ref_id, "inspector": normalize.item,
    "type": _choice("Labour", "Equipment", "Subcontractor"), "name": normalize.item,
    "count": _whole_number, "status": _choice("Working", "Idle"),
    "log_time": _time, "entry_type": _choice("Per delivery", "Daily total"), "ticket_nos": _ticket_list,
    "supplier": normalize.item, "material": normalize.item, "po_line": normalize.ref_id,
    "qty": normalize.quantity, "unit": normalize.unit,
    "inspected": _choice("Yes", "No", "Rejected"), "remarks": normalize.item,
}
LOG_HEADER_FIELDS = tuple(HEADER_LABELS)
RESOURCE_FIELDS = tuple(RESOURCE_COLUMNS)
MATERIAL_FIELDS = tuple(MATERIAL_COLUMNS)


@dataclass
class InspectorLog:
    source_file: str
    service: str
    model_version: str | None
    report_no: Field
    log_date: Field
    project_no: Field
    inspector: Field
    resources: list[dict[str, Field]]   # one dict per row, keys = RESOURCE_FIELDS
    materials: list[dict[str, Field]]   # one dict per row, keys = MATERIAL_FIELDS
    extracted_at: str | None = None
    warnings: list[str] = field(default_factory=list)
    doc_type: str = "inspector_log"
    schema_version: str = LOG_SCHEMA_VERSION
    model_id: str | None = None
    api_version: str | None = None

    def all_fields(self) -> list[Field]:
        return [getattr(self, n) for n in LOG_HEADER_FIELDS] + \
               [f for row in self.resources + self.materials for f in row.values()]

    @property
    def needs_review(self) -> bool:
        return not self.materials or any(f.needs_review for f in self.all_fields())

    def to_dict(self) -> dict:
        d = asdict(self)
        d["needs_review"] = self.needs_review
        return d


def to_inspector_rows(log: InspectorLog | dict) -> list[dict]:
    """One row per Materials Received line, in Dev's inspector_log columns.
    Report No. and log date come from the log header. Values are the normalized ones
    (raw if a value could not be normalized), blank cells are ''."""
    d = log.to_dict() if isinstance(log, InspectorLog) else log
    val = lambda f: "" if not f or (f.get("value") is None and f.get("raw") is None) else \
        (f["value"] if f.get("value") is not None else f["raw"])
    head = {"report_no": val(d["report_no"]), "log_date": val(d["log_date"])}
    return [{c: head[c] if c in head else val(row.get(c)) for c in INSPECTOR_LOG_COLUMNS}
            for row in d["materials"]]


def _mk(name, raw, conf, source, regions=None):
    return make_field(name, raw, conf, source, regions, normalizer=NORMALIZERS[name])


def _blank():
    """An empty cell where empty is allowed: nothing to check."""
    return Field(needs_review=False, review_reasons=[])


def _header(raw: dict, name: str, words: _WordIndex) -> Field:
    """Key-value pairs first ('Date:' -> '2026-11-05'); then a 'Label: value' table cell."""
    best = None
    for kv in raw.get("keyValuePairs") or []:
        val = kv.get("value") or {}
        text = (val.get("content") or "").strip()
        r = label_rank((kv.get("key") or {}).get("content"), HEADER_LABELS[name])
        if text and "\n" not in text and r is not None and (best is None or r < best[0]):
            best = (r, text, kv.get("confidence"), val.get("boundingRegions", []), "kv_pair")
    if best is None:
        for t in raw.get("tables") or []:
            for cell in t.get("cells", []):
                label, sep, value = (cell.get("content") or "").partition(":")
                r = label_rank(label, HEADER_LABELS[name])
                if sep and value.strip() and r is not None and (best is None or r < best[0]):
                    best = (r, value.strip(), words.confidence(cell.get("spans")),
                            cell.get("boundingRegions", []), "table_cell")
    if best is None:
        return Field.missing("label not found on log")
    _, text, conf, regions, source = best
    return _mk(name, text, conf, source, regions)


def _table_rows(raw: dict, columns: dict[str, list[str]], required: tuple[str, ...], words: _WordIndex):
    """Rows of the table whose header row names the most of `columns` (must include `required`)."""
    best = None
    for t in raw.get("tables") or []:
        grid = _cell_grid(t)
        cols, header_end = {}, 0
        for (r, c), cell in sorted(grid.items()):
            if r > 1:
                continue
            for fname, syns in columns.items():
                if fname not in cols and label_rank(cell.get("content"), syns) is not None:
                    cols[fname], header_end = c, max(header_end, r)
        if all(k in cols for k in required) and (best is None or len(cols) > len(best[1])):
            best = (t, cols, header_end)
    if best is None:
        return None
    t, cols, header_end = best
    grid, rows = _cell_grid(t), []
    for r in range(header_end + 1, t["rowCount"]):
        cells = {f: grid.get((r, c)) for f, c in cols.items()}
        if not any(c and (c.get("content") or "").strip() for c in cells.values()):
            continue   # blank ruled row on the form
        row = {}
        for f in columns:
            cell = cells.get(f)
            text = (cell or {}).get("content")
            if text and text.strip():
                row[f] = _mk(f, text, words.confidence(cell.get("spans")), "table_cell",
                             cell.get("boundingRegions", []))
            else:
                row[f] = _blank() if f in OPTIONAL else Field.missing("column/cell empty")
        rows.append(row)
    return rows


class AdiLogExtractor(Extractor):
    name = "azure-di/prebuilt-layout"

    def analyze(self, log_path):
        return _analyze("prebuilt-layout", Path(log_path), features=["keyValuePairs"])

    def parse(self, raw, log_path) -> InspectorLog:
        words, warnings = _WordIndex(raw), []
        materials = _table_rows(raw, MATERIAL_COLUMNS, ("ticket_nos", "qty"), words)
        resources = _table_rows(raw, RESOURCE_COLUMNS, ("type", "count"), words)
        if materials is None:
            warnings.append("no Materials Received table found")
        if resources is None:
            warnings.append("no Contractor Resources table found")
        return InspectorLog(source_file=str(log_path), service=self.name, model_version=raw.get("modelVersion"),
                            **{n: _header(raw, n, words) for n in LOG_HEADER_FIELDS},
                            resources=resources or [], materials=materials or [],
                            extracted_at=now_iso(), warnings=warnings,
                            model_id=raw.get("modelId"), api_version=raw.get("apiVersion"))
