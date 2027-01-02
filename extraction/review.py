"""Apply a person's review (confirm or correct) to an ExtractionResult before the rules check.

"AI drafts, people approve": every flagged field must be confirmed or corrected by a person
before the ticket is sent. The AI's own reading is kept alongside the final value for audit.

Review keys match the UI:
    "h-<field>"       a header field (po_number, source_ticket_id, date), applies to every line
    "l<i>-<field>"    a line field (item, quantity, unit) on line index i (0-based)
Values: {"action": "confirmed"} or {"action": "edited", "value": "<text the person typed>"}
"""
from __future__ import annotations

import re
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


MAX_TEXT = 200
_QUANTITY = re.compile(r"(\d{1,3}(,\d{3})+|\d+)(\.\d+)?")
_REFERENCE = re.compile(r"(?=.*\d)[A-Z0-9]+(-[A-Z0-9]+)*")   # PO-5001, DT-501


def normalize_edit(
    name: str,
    text,
    *,
    normalizers=None,
    quantity_fields: tuple[str, ...] = ("quantity",),
    reference_fields: tuple[str, ...] = ("po_number", "source_ticket_id"),
    reference_list_fields: tuple[str, ...] = (),
    date_fields: tuple[str, ...] = ("date",),
    echo_unreadable: bool = True,
) -> object:
    """A value typed by a person. Stricter than reading the AI: nothing is guessed or trimmed away."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError(f"{name}: a corrected value must be non-empty text")
    text = text.strip()
    if len(text) > MAX_TEXT:
        raise ValueError(f"{name}: longer than {MAX_TEXT} characters")
    if name in quantity_fields and not _QUANTITY.fullmatch(text):
        raise ValueError(f"{name}: '{text}' must be a plain positive number, without a unit")
    value, problem = (normalizers or normalize.NORMALIZERS)[name](text)
    if value is None:
        if not echo_unreadable:
            raise ValueError(f"{name}: {problem or 'empty value'}")
        raise ValueError(f"{name}: '{text}' can't be read")
    if problem:   # includes unrecognized units and ambiguous dates
        raise ValueError(f"{name}: {problem}" + (" (use YYYY-MM-DD)" if name in date_fields else ""))
    if name in quantity_fields and value <= 0:
        raise ValueError(f"{name}: must be greater than zero")
    if name in reference_fields and not _REFERENCE.fullmatch(value):
        raise ValueError(f"{name}: '{text}' is not a reference number")
    if name in reference_list_fields and not all(_REFERENCE.fullmatch(p) for p in value.split(", ")):
        raise ValueError(f"{name}: '{text}' is not a valid ticket number list")
    return value


def apply_review(result: ExtractionResult, review: dict) -> list[dict]:
    """Check the review covers every flagged field, apply corrections in place, and
    return one record per field per line for the audit table."""
    if review is None:
        review = {}
    if not isinstance(review, dict):
        raise ValueError("bad review payload")
    known = {_key(n, i) for i in range(len(result.lines)) for n in HEADER_FIELDS + LINE_FIELDS}
    if bad := sorted(set(review) - known):
        raise ValueError(f"unknown review fields: {', '.join(bad)}")

    unresolved = sorted({_key(n, i) for i, ln in enumerate(result.lines)
                         for n, f in ln.fields().items() if f.needs_review} - set(review))
    if unresolved:
        raise ValueError(f"{len(unresolved)} flagged field(s) not yet confirmed or corrected: "
                         + ", ".join(unresolved))

    fields = {_key(n, i): f for i, ln in enumerate(result.lines) for n, f in ln.fields().items()}
    edits = {}
    for k, r in review.items():
        action = r.get("action") if isinstance(r, dict) else None
        if action not in ("confirmed", "edited"):
            raise ValueError(f"{k}: action must be 'confirmed' or 'edited'")
        if set(r) - ({"action", "value"} if action == "edited" else {"action"}):
            raise ValueError(f"{k}: unexpected data in review entry")
        if action == "edited":
            edits[k] = normalize_edit(k.split("-", 1)[1], r.get("value"))
        elif fields[k].value is None and (fields[k].raw is None or "could not normalize" in fields[k].review_reasons):
            raise ValueError(f"{k}: there is no usable value to confirm; type the value")

    now = datetime.now().isoformat(timespec="seconds")
    records = []
    for i, ln in enumerate(result.lines):
        for name, f in ln.fields().items():
            k = _key(name, i)
            action = review.get(k, {}).get("action", "not flagged")
            rec = {"line_index": i, "line_no": ln.line_no, "field_name": name, "ai_raw": f.raw,
                   "ai_value": None if f.value is None else str(f.value), "ai_confidence": f.confidence,
                   "ai_flagged": int(f.needs_review), "action": action, "reviewed_at": now}
            final = edits.get(k, f.value)
            rec["final_value"] = None if final is None else str(final)
            records.append(rec)
    # Apply edits only after every AI value is recorded: header Field objects are shared by
    # all lines, so editing inside the loop above would log the correction as the AI's reading.
    for k, value in edits.items():
        fields[k].value = value              # the person's value is what the rules engine checks
        if k.startswith("h-"):
            for ln in result.lines:
                getattr(ln, k[2:]).value = value
    return records
