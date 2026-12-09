"""Read the inspector log source file (Dev's template, filled with Arpit's rule 7 cases).

ground_truth_logs/inspector_logs.xlsx is the ONE source for log data. The image prompts,
the extraction ground truth and the answer key all come from it, so they can't drift apart.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRUTH_XLSX = ROOT / "ground_truth_logs" / "inspector_logs.xlsx"

# Dev's inspector_log table columns, in the order of the Materials Received tab.
MATERIAL_COLS = ["report_no", "log_date", "log_time", "entry_type", "ticket_nos", "supplier",
                 "material", "po_line", "qty", "unit", "inspected", "remarks"]
TABS = {
    "Log Header": ["report_no", "log_date", "project_name", "project_no", "contract_no", "contractor",
                   "contract_admin", "inspector", "hours_from", "hours_to"],
    "Site Conditions": ["report_no", "weather", "temperature_c", "precipitation", "ground", "weather_delay_h"],
    "Contractor Resources": ["report_no", "type", "name", "count", "status", "notes"],
    "Work Completed": ["report_no", "description", "location", "contract_item", "qty", "unit"],
    "Materials Received": MATERIAL_COLS,
}


def _rows(ws, cols):
    out = []
    for row in ws.iter_rows(min_row=5, values_only=True):   # header is on row 4
        row = (list(row) + [None] * len(cols))[:len(cols)]
        if row[0]:
            out.append({c: ("" if v is None else v) for c, v in zip(cols, row)})
    return out


def load_logs(path=TRUTH_XLSX):
    """Return one dict per report: header fields plus site, resources, work and materials lists."""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=True)
    tabs = {name: _rows(wb[name], cols) for name, cols in TABS.items()}
    logs = []
    for h in tabs["Log Header"]:
        rno = h["report_no"]
        pick = lambda tab: [r for r in tabs[tab] if r["report_no"] == rno]
        logs.append({**h,
                     "site": (pick("Site Conditions") or [{}])[0],
                     "resources": pick("Contractor Resources"),
                     "work": pick("Work Completed"),
                     "materials": pick("Materials Received"),
                     "image": f"imgs/{rno}_{h['log_date']}.png"})
    return logs


def fmt_qty(q):
    """60 -> '60', 37.5 -> '37.5', 1200 -> '1,200' (as a person would type it on a form)."""
    if q == "" or q is None:
        return ""
    q = float(q)
    return f"{q:,.0f}" if q == int(q) else f"{q:,}"
