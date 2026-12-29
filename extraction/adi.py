"""Azure Document Intelligence extractors (API 2024-11-30, SDK azure-ai-documentintelligence 1.0.x).

Two training-free configurations are compared:
  AdiLayoutExtractor  - prebuilt-layout + keyValuePairs add-on, mapped to our fields by label synonyms
  AdiInvoiceExtractor - prebuilt-invoice, mapping its typed fields (PurchaseOrder, InvoiceId, Items...)

parse() works on the plain dict from AnalyzeResult.as_dict() (camelCase keys), so saved
responses can be re-parsed offline without spending free-tier pages.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

from .base import Extractor, make_field, now_iso
from .schema import ExtractionResult, Field, TicketLine

# ---------------------------------------------------------------- label synonyms
# Lower rank wins when several labels match (e.g. "Delivery Date" beats a signature-block "Date").
HEADER_LABELS = {
    "po_number": ["po number", "po no", "po", "purchase order", "purchase order number", "purchase order no",
                  "p o number", "p o"],
    "source_ticket_id": ["ticket number", "ticket no", "delivery ticket number", "delivery ticket no",
                         "ticket", "slip number", "slip no", "scale ticket", "weigh ticket", "ticket id"],
    "date": ["delivery date", "date delivered", "delivered", "ship date", "date"],
}
COLUMN_LABELS = {
    "item": ["item", "description", "item description", "material", "product", "material description"],
    "quantity": ["quantity", "qty", "qty delivered", "quantity delivered", "qty shipped", "net qty", "net"],
    "unit": ["unit", "units", "uom", "u m", "unit of measure"],
}


def norm_label(s: str | None) -> str:
    s = (s or "").lower()
    s = re.sub(r"[#:.’'()/]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def label_rank(text: str | None, synonyms: list[str]) -> int | None:
    t = norm_label(text)
    return synonyms.index(t) if t in synonyms else None


def _is_any_label(text: str | None) -> bool:
    return any(label_rank(text, syns) is not None for syns in (*HEADER_LABELS.values(), *COLUMN_LABELS.values()))


def _client():
    from azure.ai.documentintelligence import DocumentIntelligenceClient
    from azure.core.credentials import AzureKeyCredential
    from dotenv import load_dotenv

    load_dotenv()
    endpoint, key = os.getenv("AZURE_DI_ENDPOINT"), os.getenv("AZURE_DI_KEY")
    if not endpoint or not key:
        raise RuntimeError("Set AZURE_DI_ENDPOINT and AZURE_DI_KEY in .env (see .env.example)")
    return DocumentIntelligenceClient(endpoint, AzureKeyCredential(key))


def _analyze(model_id: str, path: Path, features: list[str] | None = None) -> dict:
    with open(path, "rb") as f:
        poller = _client().begin_analyze_document(model_id, body=f, features=features)
    return poller.result().as_dict()


# ---------------------------------------------------------------- layout helpers
class _WordIndex:
    """Table cells carry no confidence in ADI, so we derive it from the OCR words inside the cell."""

    def __init__(self, raw: dict):
        self.words = [w for p in raw.get("pages", []) for w in p.get("words", [])]

    def confidence(self, spans: list[dict] | None) -> float | None:
        confs = []
        for sp in spans or []:
            lo, hi = sp["offset"], sp["offset"] + sp["length"]
            confs += [w["confidence"] for w in self.words if lo <= w["span"]["offset"] < hi]
        # min, not mean: one shaky character in "PO-56I904" should flag the whole value
        return min(confs) if confs else None


def _cell_grid(table: dict) -> dict[tuple[int, int], dict]:
    return {(c["rowIndex"], c["columnIndex"]): c for c in table.get("cells", [])}


def _find_header_in_kv(raw: dict, name: str):
    best = None
    for kv in raw.get("keyValuePairs", []) or []:
        val = kv.get("value") or {}
        if not (val.get("content") or "").strip():
            continue
        r = label_rank((kv.get("key") or {}).get("content"), HEADER_LABELS[name])
        if r is not None and (best is None or r < best[0]):
            best = (r, val["content"], kv.get("confidence"), val.get("boundingRegions", []))
    return best


def _find_header_in_tables(raw: dict, name: str, words: _WordIndex):
    """Label|value side by side, or label header with value in the cell below."""
    best = None
    for t in raw.get("tables", []) or []:
        grid = _cell_grid(t)
        for (r, c), cell in grid.items():
            rank = label_rank(cell.get("content"), HEADER_LABELS[name])
            if rank is None:
                continue
            for nb in (grid.get((r, c + 1)), grid.get((r + 1, c))):
                # neighbour must be a value, not another label ("Ticket No. | PO No. | Delivery Date" header rows)
                if nb and (nb.get("content") or "").strip() and not _is_any_label(nb["content"]):
                    cand = (rank, nb["content"], words.confidence(nb.get("spans")), nb.get("boundingRegions", []))
                    if best is None or rank < best[0]:
                        best = cand
                    break
    return best


def _header_field(raw: dict, name: str, words: _WordIndex) -> Field:
    hit = _find_header_in_kv(raw, name)
    source = "kv_pair"
    if hit is None:
        hit, source = _find_header_in_tables(raw, name, words), "table_cell"
    if hit is None and name == "po_number":
        m = re.search(r"\bP\.?O\.?\s*(?:No\.?|Number|#)?\s*[:#]?\s*([A-Z]{0,3}-?\d{4,})", raw.get("content", ""), re.I)
        if m:
            return make_field(name, m.group(1), None, "regex", extra_reasons=["found by text pattern, not a labelled field"])
    if hit is None:
        return Field.missing("label not found on ticket")
    _, text, conf, regions = hit
    return make_field(name, text, conf, source, regions)


def _line_item_rows(raw: dict, words: _WordIndex) -> list[dict]:
    """Find the table with item + qty columns; header may span the first rows."""
    best_table, best_cols, best_header_end = None, None, None
    for t in raw.get("tables", []) or []:
        grid = _cell_grid(t)
        cols, header_rows = {}, set()
        for (r, c), cell in grid.items():
            if r > 2:
                continue
            for fname, syns in COLUMN_LABELS.items():
                if label_rank(cell.get("content"), syns) is not None and fname not in cols:
                    cols[fname] = c
                    header_rows.add(r)
        if "item" in cols and "quantity" in cols and (best_cols is None or len(cols) > len(best_cols)):
            best_table, best_cols, best_header_end = t, cols, max(header_rows)
    if best_table is None:
        return []
    grid = _cell_grid(best_table)
    rows = []
    for r in range(best_header_end + 1, best_table["rowCount"]):
        row = {}
        for fname, c in best_cols.items():
            cell = grid.get((r, c))
            if cell and (cell.get("content") or "").strip():
                row[fname] = (cell["content"], words.confidence(cell.get("spans")), cell.get("boundingRegions", []))
        if "item" in row or "quantity" in row:
            rows.append(row)
    return rows


class AdiLayoutExtractor(Extractor):
    name = "azure-di/prebuilt-layout"

    def analyze(self, ticket_path):
        return _analyze("prebuilt-layout", Path(ticket_path), features=["keyValuePairs"])

    def parse(self, raw, ticket_path):
        words = _WordIndex(raw)
        header = {n: _header_field(raw, n, words) for n in ("po_number", "source_ticket_id", "date")}
        warnings, lines = [], []
        rows = _line_item_rows(raw, words)
        if not rows:
            warnings.append("no line-item table found")
            rows = [{}]  # keep header fields; line fields come back missing and flagged
        for i, row in enumerate(rows, start=1):
            f = {}
            for fname in ("item", "quantity", "unit"):
                f[fname] = make_field(fname, row[fname][0], row[fname][1], "table_cell", row[fname][2]) \
                    if fname in row else Field.missing("column/cell empty")
            # "18.50 tonnes" in one cell, no unit column
            if f["unit"].raw is None and f["quantity"].raw:
                m = re.fullmatch(r"\s*[\d.,]+\s*([A-Za-z][A-Za-z .]*)", f["quantity"].raw)
                if m:
                    f["unit"] = make_field("unit", m.group(1), f["quantity"].confidence, "table_cell",
                                           f["quantity"].bounding_regions, ["unit split from quantity cell"])
            lines.append(TicketLine(line_no=i, **header, **f))
        return ExtractionResult(source_file=str(ticket_path), service=self.name, model_version=raw.get("modelVersion"),
                                model_id=raw.get("modelId"), api_version=raw.get("apiVersion"),
                                lines=lines, extracted_at=now_iso(), warnings=warnings)


class AdiInvoiceExtractor(Extractor):
    """Prebuilt invoice model used as-is: tests whether a generic typed model maps onto tickets."""
    name = "azure-di/prebuilt-invoice"
    FIELD_MAP = {"po_number": "PurchaseOrder", "source_ticket_id": "InvoiceId", "date": "InvoiceDate"}

    def analyze(self, ticket_path):
        return _analyze("prebuilt-invoice", Path(ticket_path))

    @staticmethod
    def _f(name, docfield, source="model_field"):
        if not docfield or not (docfield.get("content") or "").strip():
            return Field.missing("model did not return field")
        return make_field(name, docfield["content"], docfield.get("confidence"), source,
                          docfield.get("boundingRegions", []))

    def parse(self, raw, ticket_path):
        docs = raw.get("documents") or []
        fields = docs[0].get("fields", {}) if docs else {}
        header = {ours: self._f(ours, fields.get(theirs)) for ours, theirs in self.FIELD_MAP.items()}
        lines, warnings = [], []
        items = (fields.get("Items") or {}).get("valueArray") or []
        if not items:
            warnings.append("model returned no Items")
            items = [{}]  # keep header fields; line fields come back missing and flagged
        for i, it in enumerate(items, start=1):
            obj = it.get("valueObject") or {}
            lines.append(TicketLine(line_no=i, **header,
                                    item=self._f("item", obj.get("Description")),
                                    quantity=self._f("quantity", obj.get("Quantity")),
                                    unit=self._f("unit", obj.get("Unit"))))
        return ExtractionResult(source_file=str(ticket_path), service=self.name, model_version=raw.get("modelVersion"),
                                model_id=raw.get("modelId"), api_version=raw.get("apiVersion"),
                                lines=lines, extracted_at=now_iso(), warnings=warnings)


EXTRACTORS = {"adi-layout": AdiLayoutExtractor, "adi-invoice": AdiInvoiceExtractor}
