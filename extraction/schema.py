"""Output schema for AI extraction.

Every extracted field keeps four things (README requirement):
  raw         - exactly what the service read
  value       - lightly normalized value handed to the rules engine
  confidence  - service confidence 0..1 (None if the service gave none)
  service     - which extractor produced it (stored once on the result)
plus where it came from on the page, for the review screen.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

SCHEMA_VERSION = "1.0"

HEADER_FIELDS = ("po_number", "source_ticket_id", "date")
LINE_FIELDS = ("item", "quantity", "unit")
ALL_FIELDS = HEADER_FIELDS + LINE_FIELDS


@dataclass
class Field:
    raw: str | None = None
    value: Any = None
    confidence: float | None = None
    source: str | None = None  # e.g. "kv_pair", "table", "model_field", "regex"
    bounding_regions: list[dict] = field(default_factory=list)  # [{pageNumber, polygon}]
    needs_review: bool = True
    review_reasons: list[str] = field(default_factory=list)

    @classmethod
    def missing(cls, reason: str = "not found") -> "Field":
        return cls(needs_review=True, review_reasons=[reason])


@dataclass
class TicketLine:
    line_no: int
    po_number: Field
    source_ticket_id: Field
    date: Field
    item: Field
    quantity: Field
    unit: Field

    def fields(self) -> dict[str, Field]:
        return {name: getattr(self, name) for name in ALL_FIELDS}


@dataclass
class ExtractionResult:
    source_file: str
    service: str  # e.g. "azure-di/prebuilt-layout"
    model_version: str | None
    lines: list[TicketLine]
    raw_response_path: str | None = None
    extracted_at: str | None = None
    warnings: list[str] = field(default_factory=list)
    schema_version: str = SCHEMA_VERSION
    model_id: str | None = None      # e.g. "prebuilt-layout", as reported by the service
    api_version: str | None = None   # REST API version; not the same thing as a model version

    @property
    def needs_review(self) -> bool:
        return not self.lines or any(f.needs_review for ln in self.lines for f in ln.fields().values())

    def to_dict(self) -> dict:
        d = asdict(self)
        d["needs_review"] = self.needs_review
        return d


def validate(d: dict) -> list[str]:
    """Structural check of an ExtractionResult dict. Returns a list of problems (empty == valid)."""
    problems = []
    for key in ("schema_version", "source_file", "service", "lines"):
        if key not in d:
            problems.append(f"missing top-level key: {key}")
    lines = d.get("lines")
    if not isinstance(lines, list) or not lines:
        problems.append("lines must be a non-empty list")
        return problems
    for i, ln in enumerate(lines):
        for name in ALL_FIELDS:
            f = ln.get(name)
            if not isinstance(f, dict) or not {"raw", "value", "confidence", "needs_review"} <= f.keys():
                problems.append(f"line {i}: field {name} malformed")
                continue
            c = f["confidence"]
            if c is not None and not (0.0 <= c <= 1.0):
                problems.append(f"line {i}: {name} confidence out of range")
        q = ln.get("quantity", {}).get("value")
        if q is not None and not isinstance(q, (int, float)):
            problems.append(f"line {i}: quantity value not numeric")
    return problems
