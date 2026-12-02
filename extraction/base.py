"""The one interface the rest of the pipeline uses: extract(ticket_path) -> ExtractionResult.

Each extractor is split into two steps so evaluation never wastes free-tier pages:
  analyze(path) -> raw service response (dict, saved to disk for the audit trail)
  parse(raw, path) -> ExtractionResult   (pure function, re-runnable offline on saved responses)
"""
from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from datetime import datetime, timezone
from pathlib import Path

from . import normalize
from .schema import ExtractionResult, Field

DEFAULT_THRESHOLD = 0.80


def threshold() -> float:
    return float(os.getenv("CONFIDENCE_THRESHOLD", DEFAULT_THRESHOLD))


def make_field(name: str, raw: str | None, confidence: float | None, source: str,
               bounding_regions: list[dict] | None = None, extra_reasons: list[str] | None = None,
               normalizer=None) -> Field:
    """Normalize a raw read and decide whether a person must look at it.
    `normalizer` overrides the ticket normalizer looked up by field name (used by inspector logs)."""
    if raw is None or not str(raw).strip():
        return Field.missing("not found")
    value, problem = (normalizer or normalize.NORMALIZERS[name])(raw)
    reasons = list(extra_reasons or [])
    if problem:
        reasons.append(problem)
    if confidence is None:
        reasons.append("no confidence from service")
    elif confidence < threshold():
        reasons.append(f"low confidence ({confidence:.2f})")
    if value is None:
        reasons.append("could not normalize")
    return Field(raw=str(raw), value=value, confidence=confidence, source=source,
                 bounding_regions=bounding_regions or [], needs_review=bool(reasons), review_reasons=reasons)


class Extractor(ABC):
    name: str  # e.g. "azure-di/prebuilt-layout"

    @abstractmethod
    def analyze(self, ticket_path: str | Path) -> dict: ...

    @abstractmethod
    def parse(self, raw: dict, ticket_path: str | Path) -> ExtractionResult: ...

    def extract(self, ticket_path: str | Path, raw_dir: str | Path | None = "runs/raw") -> ExtractionResult:
        ticket_path = Path(ticket_path)
        raw = self.analyze(ticket_path)
        raw_path = None
        if raw_dir is not None:
            raw_dir = Path(raw_dir)
            raw_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            raw_path = raw_dir / f"{ticket_path.stem}.{self.name.replace('/', '_')}.{stamp}.json"
            raw_path.write_text(json.dumps(raw, indent=1), encoding="utf-8")
        result = self.parse(raw, ticket_path)
        result.raw_response_path = str(raw_path) if raw_path else None
        return result


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
