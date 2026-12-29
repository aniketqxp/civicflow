"""Offline tests: no Azure calls."""
from extraction import normalize as N
from extraction.adi import AdiInvoiceExtractor, AdiLayoutExtractor
from extraction.schema import validate
from eval.run_eval import score_ticket, summarize


def test_units_keep_physical_differences():
    assert N.unit("tonnes") == ("t", None)
    assert N.unit("t") == ("t", None)         # metric tonne, not flagged
    assert N.unit("Ton")[0] == "ton"          # short ton != tonne
    assert N.unit("ea") == ("ea", None)       # countable items, not flagged
    assert N.unit(" PCS. ")[0] == "ea"
    assert N.unit("pieces")[0] == "ea"
    assert N.unit("CY")[0] == "cy"
    assert N.unit("bags") == ("bags", "unrecognized unit (kept as read)")


def test_units_match_rules_engine_codes():
    """Every spelling the engine knows must get the same code here, or a unit check could flip."""
    from extraction.to_rules import engine
    for spelling, code in engine.UNIT_ALIASES.items():
        assert N.unit(spelling)[0] == code, spelling


def test_quantity_and_dates():
    assert N.quantity("18.50") == (18.5, None)
    assert N.quantity("1,250.00") == (1250, None)
    assert N.quantity("20.00 t")[0] == 20
    assert N.quantity("abc")[0] is None
    assert N.iso_date("November 4, 2026") == ("2026-11-04", None)
    assert N.iso_date("Jan 28, 2025") == ("2025-01-28", None)
    assert N.iso_date("Jan 28,2025") == ("2025-01-28", None)
    assert N.iso_date("28/01/2025") == ("2025-01-28", None)
    assert N.iso_date("03/04/2025")[1].startswith("ambiguous")
    assert N.ref_id("po 561904") == ("PO-561904", None)
    assert N.ref_id("DT - 284731") == ("DT-284731", None)
    assert N.item("Steel Fence Panel (8\u2019 x 4\u2019)")[0] == "Steel Fence Panel (8' x 4')"


# --- fake prebuilt-layout response builder --------------------------------
class Doc:
    def __init__(self):
        self.content, self.words = "", []

    def text(self, s, conf=0.99):
        spans = []
        for w in s.split():
            off = len(self.content)
            self.content += w + " "
            self.words.append({"content": w, "confidence": conf, "span": {"offset": off, "length": len(w)}})
            spans.append({"offset": off, "length": len(w)})
        return [{"offset": spans[0]["offset"], "length": spans[-1]["offset"] + spans[-1]["length"] - spans[0]["offset"]}]

    def table(self, rows, conf=None):
        conf = conf or {}
        cells = [{"rowIndex": r, "columnIndex": c, "content": v, "spans": self.text(v, conf.get(v, 0.99)),
                  "boundingRegions": [{"pageNumber": 1, "polygon": [0] * 8}]}
                 for r, row in enumerate(rows) for c, v in enumerate(row)]
        return {"rowCount": len(rows), "columnCount": len(rows[0]), "cells": cells}

    def raw(self, tables, kvs=()):
        return {"apiVersion": "2024-11-30", "modelId": "prebuilt-layout", "content": self.content, "tables": tables, "keyValuePairs": list(kvs),
                "pages": [{"pageNumber": 1, "words": self.words}]}


def test_layout_label_value_table_and_kv():  # img1-style
    d = Doc()
    t1 = d.table([["Ticket Number:", "DT-284731"], ["PO Number:", "PO-561904"], ["Delivery Date:", "November 4, 2026"]])
    t2 = d.table([["Item", "Quantity", "Unit"], ["Granular A", "18.50", "tonnes"]], conf={"18.50": 0.55})
    kv = {"key": {"content": "PO Number:"}, "value": {"content": "PO-561904", "boundingRegions": []}, "confidence": 0.95}
    res = AdiLayoutExtractor().parse(d.raw([t1, t2], [kv]), "x.png")
    assert not validate(res.to_dict())
    ln = res.lines[0]
    assert (ln.po_number.value, ln.po_number.source) == ("PO-561904", "kv_pair")
    assert (ln.source_ticket_id.value, ln.source_ticket_id.source) == ("DT-284731", "table_cell")
    assert ln.date.value == "2026-11-04"
    assert ln.quantity.value == 18.5 and ln.quantity.needs_review  # low word confidence -> flagged
    assert ln.unit.value == "t" and not ln.unit.needs_review


def test_layout_column_header_table_two_lines():  # img3/img4-style
    d = Doc()
    t1 = d.table([["Ticket No.", "PO No.", "Delivery Date"], ["DT-103488", "PO-009874", "Jan 29, 2025"]])
    t2 = d.table([["Line", "Item", "Qty", "Unit"], ["1", "Crushed Base", "20.00", "Ton"], ["2", "Concrete", "10.00", "CY"]])
    res = AdiLayoutExtractor().parse(d.raw([t1, t2]), "x.png")
    assert [l.source_ticket_id.value for l in res.lines] == ["DT-103488"] * 2
    assert [l.po_number.value for l in res.lines] == ["PO-009874"] * 2
    assert [(l.quantity.value, l.unit.value) for l in res.lines] == [(20, "ton"), (10, "cy")]


def test_invoice_mapping_and_scoring():
    f = lambda c, conf=0.9: {"content": c, "confidence": conf}  # noqa: E731
    raw = {"modelVersion": "x", "documents": [{"fields": {
        "PurchaseOrder": f("PO-009875"), "InvoiceDate": f("Jan 30, 2025"),
        "Items": {"valueArray": [{"valueObject": {"Description": f("Aluminum Fence Panel (6' x 8')"),
                                                  "Quantity": f("75"), "Unit": f("pcs")}}]}}}]}
    res = AdiInvoiceExtractor().parse(raw, "x.png").to_dict()
    assert res["lines"][0]["source_ticket_id"]["value"] is None  # InvoiceId missing -> flagged, not invented
    gt = {"stem": "img5", "lines": [{"po_number": "PO-009875", "source_ticket_id": "DT-103490", "date": "2025-01-30",
                                     "item": "Aluminum Fence Panel (6' x 8')", "quantity": 75, "unit": "pcs"}]}
    s = summarize([score_ticket(gt, res, None)])
    assert (s["fields_correct"], s["fields_total"], s["silent_errors"], s["caught_errors"]) == (5, 6, 0, 1)
