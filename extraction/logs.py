"""Inspector daily log extraction (Kevin's item #8). A separate document type, not a ticket field.

A log has a header (project, date, inspector) and two tables:
  Deliveries received: supplier | ticket no. | material | qty verified | unit
  Labour on site:      trade | workers | hours

The layout is synthetic (Kevin's real template has not arrived), so labels are matched by
synonyms, the same way tickets are. Every field keeps raw / value / confidence / location and
is flagged below the confidence threshold, exactly like ticket fields. The AI never decides:
cross-checking a log against tickets (rule 7) belongs to the rules engine.

Uses the same prebuilt-layout call as tickets; parse() is pure, so saved responses re-run offline.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import normalize
from .adi import _analyze, _cell_grid, _WordIndex, label_rank
from .base import Extractor, make_field, now_iso
from .schema import Field

LOG_SCHEMA_VERSION = "1.0"

HEADER_LABELS = {
    "project": ["project", "project no", "project number", "job", "job no", "contract", "contract no"],
    "date": ["date", "log date", "report date", "day"],
    "inspector": ["inspector", "inspector name", "inspected by", "site inspector"],
}
DELIVERY_COLUMNS = {
    "supplier": ["supplier", "vendor", "supplier name"],
    "ticket_id": ["ticket no", "ticket number", "ticket", "delivery ticket", "ticket id", "slip no"],
    "material": ["material", "item", "description", "product"],
    "qty_verified": ["qty verified", "quantity verified", "verified qty", "qty", "quantity", "qty received"],
    "unit": ["unit", "units", "uom", "u m"],
}
LABOUR_COLUMNS = {
    "trade": ["trade", "crew", "classification", "labour type", "labor type"],
    "workers": ["workers", "no of workers", "headcount", "crew size", "men", "number of workers"],
    "hours": ["hours", "hrs", "hours each", "hours worked"],
}


def _whole_number(raw):
    value, problem = normalize.quantity(raw)
    if value is not None and not isinstance(value, int):
        problem = problem or "worker count is not a whole number"
    return value, problem


NORMALIZERS = {
    "project": normalize.ref_id, "date": normalize.iso_date, "inspector": normalize.item,
    "supplier": normalize.item, "ticket_id": normalize.ref_id, "material": normalize.item,
    "qty_verified": normalize.quantity, "unit": normalize.unit,
    "trade": normalize.item, "workers": _whole_number, "hours": normalize.quantity,
}
DELIVERY_FIELDS = tuple(DELIVERY_COLUMNS)
LABOUR_FIELDS = tuple(LABOUR_COLUMNS)
LOG_HEADER_FIELDS = tuple(HEADER_LABELS)


@dataclass
class InspectorLog:
    source_file: str
    service: str
    model_version: str | None
    project: Field
    date: Field
    inspector: Field
    deliveries: list[dict[str, Field]]   # one dict per row, keys = DELIVERY_FIELDS
    labour: list[dict[str, Field]]       # one dict per row, keys = LABOUR_FIELDS
    extracted_at: str | None = None
    warnings: list[str] = field(default_factory=list)
    doc_type: str = "inspector_log"
    schema_version: str = LOG_SCHEMA_VERSION

    def all_fields(self) -> list[Field]:
        return [self.project, self.date, self.inspector] + \
               [f for row in self.deliveries + self.labour for f in row.values()]

    @property
    def needs_review(self) -> bool:
        return not self.deliveries or any(f.needs_review for f in self.all_fields())

    def to_dict(self) -> dict:
        d = asdict(self)
        d["needs_review"] = self.needs_review
        return d


def _mk(name, raw, conf, source, regions=None):
    return make_field(name, raw, conf, source, regions, normalizer=NORMALIZERS[name])


def _header(raw: dict, name: str, words: _WordIndex) -> Field:
    """Key-value pairs first ('Date:' -> '4 Nov 2026'); then a 'Label: value' table cell."""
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
        for (r, c), cell in grid.items():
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
            row[f] = _mk(f, text, words.confidence(cell.get("spans")), "table_cell", cell.get("boundingRegions", [])) \
                if text and text.strip() else Field.missing("column/cell empty")
        rows.append(row)
    return rows


class AdiLogExtractor(Extractor):
    name = "azure-di/prebuilt-layout"

    def analyze(self, log_path):
        return _analyze("prebuilt-layout", Path(log_path), features=["keyValuePairs"])

    def parse(self, raw, log_path) -> InspectorLog:
        words, warnings = _WordIndex(raw), []
        deliveries = _table_rows(raw, DELIVERY_COLUMNS, ("ticket_id", "qty_verified"), words)
        labour = _table_rows(raw, LABOUR_COLUMNS, ("trade", "workers"), words)
        if deliveries is None:
            warnings.append("no deliveries table found")
        if labour is None:
            warnings.append("no labour table found")
        return InspectorLog(source_file=str(log_path), service=self.name, model_version=raw.get("modelVersion"),
                            **{n: _header(raw, n, words) for n in LOG_HEADER_FIELDS},
                            deliveries=deliveries or [], labour=labour or [],
                            extracted_at=now_iso(), warnings=warnings)
