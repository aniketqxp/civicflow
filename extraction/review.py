"""Apply a person's review (confirm or correct) to an ExtractionResult before the rules check.

"AI drafts, people approve": every flagged field must be confirmed or corrected by a person
before the ticket is sent. The AI's own reading is kept alongside the final value for audit.

Review keys match the UI:
    "h-<field>"       a header field (po_number, source_ticket_id, date), applies to every line
    "l<i>-<field>"    a line field (item, quantity, unit) on line index i (0-based)
Values: {"action": "confirmed"} or {"action": "edited", "value": "<text the person typed>"}
"""
from __future__ import annotations

from datetime import datetime

from . import normalize
from .schema import HEADER_FIELDS, LINE_FIELDS, ExtractionResult

FIELD_REVIEWS_SQL = """
CREATE TABLE IF NOT EXISTS field_reviews (      -- AI value vs the value a person approved
    review_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id INTEGER NOT NULL REFERENCES submissions(submission_id),
    ticket_id     TEXT NOT NULL,
    line_no       INTEGER NOT NULL,
    field_name    TEXT NOT NULL,
    ai_raw        TEXT,                -- exactly what the service read (never overwritten)
    ai_value      TEXT,                -- AI value after light normalization
    ai_confidence REAL,
    ai_flagged    INTEGER NOT NULL,
    action        TEXT NOT NULL CHECK (action IN ('confirmed', 'edited', 'not flagged')),
    final_value   TEXT,                -- what was sent to the rules engine
    reviewed_at   TEXT NOT NULL
);
"""


def _key(name: str, i: int) -> str:
    return f"h-{name}" if name in HEADER_FIELDS else f"l{i}-{name}"


def _normalize_edit(name: str, text) -> object:
    text = "" if text is None else str(text)
    value, problem = normalize.NORMALIZERS[name](text)
    if value is None:
        raise ValueError(f"{name}: '{text}' is empty or can't be read")
    if name in ("quantity", "date") and problem:   # a typed number or date must be unambiguous
        raise ValueError(f"{name}: {problem}" + (" (use YYYY-MM-DD)" if name == "date" else ""))
    return value


def apply_review(result: ExtractionResult, review: dict) -> list[dict]:
    """Check the review covers every flagged field, apply corrections in place, and
    return one record per field per line for the audit table."""
    review = review or {}
    known = {_key(n, i) for i in range(len(result.lines)) for n in HEADER_FIELDS + LINE_FIELDS}
    if bad := sorted(set(review) - known):
        raise ValueError(f"unknown review fields: {', '.join(bad)}")

    unresolved = sorted({_key(n, i) for i, ln in enumerate(result.lines)
                         for n, f in ln.fields().items() if f.needs_review} - set(review))
    if unresolved:
        raise ValueError(f"{len(unresolved)} flagged field(s) not yet confirmed or corrected: "
                         + ", ".join(unresolved))

    edits = {}
    for k, r in review.items():
        if r.get("action") == "edited":
            edits[k] = _normalize_edit(k.split("-", 1)[1], r.get("value"))
        elif r.get("action") != "confirmed":
            raise ValueError(f"{k}: action must be 'confirmed' or 'edited'")

    now = datetime.now().isoformat(timespec="seconds")
    records = []
    for i, ln in enumerate(result.lines):
        for name, f in ln.fields().items():
            k = _key(name, i)
            action = review.get(k, {}).get("action", "not flagged")
            rec = {"line_index": i, "line_no": ln.line_no, "field_name": name, "ai_raw": f.raw,
                   "ai_value": None if f.value is None else str(f.value), "ai_confidence": f.confidence,
                   "ai_flagged": int(f.needs_review), "action": action, "reviewed_at": now}
            if k in edits:
                f.value = edits[k]           # the person's value is what the rules engine checks
            rec["final_value"] = None if f.value is None else str(f.value)
            records.append(rec)
    return records
