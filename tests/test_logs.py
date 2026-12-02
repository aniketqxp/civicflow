"""Offline tests for inspector log extraction and scoring: no Azure calls."""
from eval.run_log_eval import score_log, summarize
from extraction.logs import AdiLogExtractor
from tests.test_offline import Doc

GT = {"file": "imgs/LOG_test.png", "project": "CF-DEMO-01", "date": "2026-11-09", "inspector": "M. Chen",
      "deliveries": [{"supplier": "CivicFlow Demo Supply", "ticket_id": "DT-504", "material": "HDPE conduit 50 mm",
                      "qty_verified": 40, "unit": "m"},
                     {"supplier": "CivicFlow Demo Supply", "ticket_id": "DT-505", "material": "Granular base",
                      "qty_verified": 12.5, "unit": "t"}],
      "labour": [{"trade": "Electrical crew", "workers": 2, "hours": 8}]}


def _log(qty_conf=0.99, second_row=True, header_in_cells=False):
    d = Doc()
    rows = [["Supplier", "Ticket No.", "Material", "Qty Verified", "Unit"],
            ["CivicFlow Demo Supply", "DT-504", "HDPE conduit 50 mm", "40", "m"]]
    if second_row:
        rows.append(["CivicFlow Demo Supply", "DT-505", "Granular base", "12.5", "tonnes"])
    tables = [d.table(rows, conf={"12.5": qty_conf}),
              d.table([["Trade", "Workers", "Hours"], ["Electrical crew", "2", "8"]])]
    blank = {"rowIndex": 2, "columnIndex": 0, "content": "", "spans": []}   # blank ruled row on the form
    tables[1]["cells"].append(blank); tables[1]["rowCount"] = 3
    kvs = []
    if header_in_cells:   # no key-value pairs: "Label: value" inside one table cell
        tables.insert(0, d.table([["Project: CF-DEMO-01", "Date: 9 Nov 2026", "Inspector: M. Chen"]]))
    else:
        for k, v in (("Project:", "CF-DEMO-01"), ("Date:", "9 Nov 2026"), ("Inspector:", "M. Chen"),
                     ("Inspector signature:", "M. Chen"), ("Ticket No.", "DT-504\nDT-505")):
            kvs.append({"key": {"content": k}, "value": {"content": v, "boundingRegions": []}, "confidence": 0.99})
    raw = {"content": d.content, "tables": tables, "keyValuePairs": kvs, "pages": [{"pageNumber": 1, "words": d.words}]}
    return AdiLogExtractor().parse(raw, GT["file"])


def test_log_reads_header_and_both_tables():
    log = _log()
    assert (log.project.value, log.date.value, log.inspector.value) == ("CF-DEMO-01", "2026-11-09", "M. Chen")
    assert [r["ticket_id"].value for r in log.deliveries] == ["DT-504", "DT-505"]
    assert log.deliveries[1]["unit"].value == "t"            # "tonnes" -> team code
    assert len(log.labour) == 1                              # blank ruled row skipped
    assert (log.labour[0]["workers"].value, log.labour[0]["hours"].value) == (2, 8)
    assert not log.needs_review and not log.warnings
    assert summarize([score_log(GT, log)])["fields_correct"] == 16   # 3 header + 2x5 deliveries + 3 labour


def test_log_header_from_label_value_cells():
    log = _log(header_in_cells=True)
    assert (log.project.value, log.date.value, log.inspector.value) == ("CF-DEMO-01", "2026-11-09", "M. Chen")


def test_low_confidence_is_flagged_and_missed_row_is_silent():
    s = summarize([score_log(GT, _log(qty_conf=0.5))])
    assert (s["silent_errors"], s["false_alarms"]) == (0, 1)  # right value, but a person must check it
    s = summarize([score_log(GT, _log(second_row=False))])
    assert s["silent_errors"] == 5                            # a dropped delivery is the dangerous case


def test_wrong_value_is_counted():
    gt = {**GT, "labour": [{"trade": "Electrical crew", "workers": 3, "hours": 8}]}
    s = summarize([score_log(gt, _log())])
    assert (s["fields_correct"], s["silent_errors"]) == (15, 1)
