"""Offline tests for inspector log extraction, the inspector_log export, and scoring: no Azure calls."""
from eval.log_truth import load_logs
from eval.run_log_eval import score_log, summarize
from extraction.logs import INSPECTOR_LOG_COLUMNS, AdiLogExtractor, to_inspector_rows
from tests.test_offline import Doc

MAT_HEAD = ["Time", "Entry type", "Ticket No.", "Supplier", "Material", "PO line", "Qty", "Unit", "Inspected?", "Remarks"]
GT = {"report_no": "IDL-003", "log_date": "2026-11-09", "project_no": "CF-DEMO-01", "inspector": "M. Chen",
      "resources": [{"type": "Labour", "name": "Electrical crew", "count": 2, "status": ""},
                    {"type": "Equipment", "name": "Loader", "count": 1, "status": "Working"}],
      "materials": [{"log_time": "08:20", "entry_type": "Per delivery", "ticket_nos": "DT-504",
                     "supplier": "CivicFlow Demo Supply", "material": "HDPE conduit 50 mm", "po_line": "PO-5004",
                     "qty": 40, "unit": "m", "inspected": "Yes", "remarks": ""},
                    {"log_time": "", "entry_type": "Daily total", "ticket_nos": "DT-505, DT-510, DT-511",
                     "supplier": "CivicFlow Demo Supply", "material": "Granular base", "po_line": "PO-5005",
                     "qty": 37.5, "unit": "t", "inspected": "Yes", "remarks": "3 trucks"}]}


def _blank(t, r, c):
    t["cells"] = [x for x in t["cells"] if (x["rowIndex"], x["columnIndex"]) != (r, c)]
    t["cells"].append({"rowIndex": r, "columnIndex": c, "content": "", "spans": []})


def _log(qty_conf=0.99, second_row=True, header_in_cells=False):
    d = Doc()
    mats = [MAT_HEAD, ["08:20", "Per delivery", "DT-504", "CivicFlow Demo Supply", "HDPE conduit 50 mm",
                       "PO-5004", "40", "m", "Yes", "-"]]
    if second_row:   # ticket cell wrapped onto two lines on the form
        mats.append(["-", "Daily total", "DT-505, DT-510,\nDT-511", "CivicFlow Demo Supply", "Granular base",
                     "PO-5005", "37.5", "tonnes", "Yes", "3 trucks"])
    t_mat = d.table(mats, conf={"37.5": qty_conf})
    _blank(t_mat, 1, 9)
    if second_row:
        _blank(t_mat, 2, 0)
    t_res = d.table([["Type", "Trade / equipment", "Count", "Status"],
                     ["Labour", "Electrical crew", "2", "-"], ["Equipment", "Loader", "1", "Working"]])
    _blank(t_res, 1, 3)
    t_res["cells"].append({"rowIndex": 3, "columnIndex": 0, "content": "", "spans": []}); t_res["rowCount"] = 4
    tables, kvs = [t_mat, t_res], []
    header = (("Report No.:", "IDL-003"), ("Date:", "2026-11-09"), ("Project no.:", "CF-DEMO-01"), ("Inspector:", "M. Chen"))
    if header_in_cells:   # no key-value pairs: "Label: value" inside one table cell
        tables.insert(0, d.table([[f"{k} {v}" for k, v in header]]))
    else:
        for k, v in header + (("Inspector signature:", "M. Chen"), ("Ticket No.", "DT-504\nDT-505")):
            kvs.append({"key": {"content": k}, "value": {"content": v, "boundingRegions": []}, "confidence": 0.99})
    return AdiLogExtractor().parse(d.raw(tables, kvs), "imgs/IDL-003_2026-11-09.png")


def test_log_reads_header_resources_and_materials():
    log = _log()
    assert [getattr(log, n).value for n in ("report_no", "log_date", "project_no", "inspector")] == \
        ["IDL-003", "2026-11-09", "CF-DEMO-01", "M. Chen"]
    assert [r["ticket_nos"].value for r in log.materials] == ["DT-504", "DT-505, DT-510, DT-511"]
    assert log.materials[1]["unit"].value == "t"             # "tonnes" -> team code
    assert len(log.resources) == 2                           # blank ruled row skipped
    assert not log.needs_review and not log.warnings         # blank Time / Status / Remarks are allowed
    s = summarize([score_log(GT, log)])
    assert s["fields_correct"] == s["fields_total"] == 4 + 2 * 10 + 2 * 4


def test_header_from_label_value_cells():
    log = _log(header_in_cells=True)
    assert (log.report_no.value, log.log_date.value, log.inspector.value) == ("IDL-003", "2026-11-09", "M. Chen")


def test_inspector_rows_use_devs_columns():
    rows = to_inspector_rows(_log())
    assert list(rows[0]) == INSPECTOR_LOG_COLUMNS
    assert rows[1] == {"report_no": "IDL-003", "log_date": "2026-11-09", "log_time": "", "entry_type": "Daily total",
                       "ticket_nos": "DT-505, DT-510, DT-511", "supplier": "CivicFlow Demo Supply",
                       "material": "Granular base", "po_line": "PO-5005", "qty": 37.5, "unit": "t",
                       "inspected": "Yes", "remarks": "3 trucks"}


def test_low_confidence_is_flagged_and_missed_row_is_silent():
    s = summarize([score_log(GT, _log(qty_conf=0.5))])
    assert (s["silent_errors"], s["false_alarms"]) == (0, 1)  # right value, but a person must check it
    s = summarize([score_log(GT, _log(second_row=False))])
    assert s["silent_errors"] == 10                           # a dropped delivery is the dangerous case


def test_wrong_value_is_counted():
    gt = {**GT, "resources": [{**GT["resources"][0], "count": 3}, GT["resources"][1]]}
    s = summarize([score_log(gt, _log())])
    assert (s["fields_total"] - s["fields_correct"], s["silent_errors"]) == (1, 1)


def test_truth_file_matches_images():
    logs = load_logs()
    assert [g["report_no"] for g in logs] == [f"IDL-00{i}" for i in range(1, 6)]
    assert sum(len(g["materials"]) for g in logs) == 8
