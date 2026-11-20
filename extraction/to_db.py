"""Map an ExtractionResult onto Dev's AIExtractions table (one row per field per line).

Column names follow data_model.md v02 and are PROVISIONAL until Dev confirms names/types.
Each ticket line becomes its own DeliveryDraft (a draft has exactly one POLineID), so the
caller passes one draft_id per line.
"""
from __future__ import annotations

import json

from .schema import ALL_FIELDS, ExtractionResult

FIELD_NAMES = {"po_number": "PO number", "item": "item", "unit": "unit", "quantity": "quantity",
               "date": "date", "source_ticket_id": "source ticket id"}  # last one is not yet in the model


def ai_extraction_rows(result: ExtractionResult, draft_ids: list[int]) -> list[dict]:
    if len(draft_ids) != len(result.lines):
        raise ValueError("need one DraftID per ticket line")
    rows = []
    for draft_id, line in zip(draft_ids, result.lines):
        for name in ALL_FIELDS:
            f = getattr(line, name)
            rows.append({
                "DraftID": draft_id,
                "FieldName": FIELD_NAMES[name],
                "AIValue": None if f.value is None else str(f.value),   # never overwritten
                "AIRawValue": f.raw,                                     # proposed extra column
                "Confidence": f.confidence,
                "NeedsReview": int(f.needs_review),                      # proposed extra column
                "BoundingRegions": json.dumps(f.bounding_regions),      # proposed extra column
                "FinalValue": None,       # set after the receiving user checks it
                "CorrectedByID": None,
                "AIService": result.service,
            })
    return rows
