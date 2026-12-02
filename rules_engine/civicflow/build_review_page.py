"""Build the PM review page (review_page.html) from the rules engine's database.

Runs CF-01 to CF-10 through the engine, reads the results back out of SQLite and puts them
into a single HTML page that opens in any browser (no internet or server needed).

    python build_review_page.py
"""
import json
import sys
from datetime import datetime
from pathlib import Path

from load_test_pack import load, rows
from engine import submit_ticket

HERE = Path(__file__).parent
path = sys.argv[1] if len(sys.argv) > 1 else HERE / "CivicFlow_Sprint5_Test_Pack.xlsx"
conn, wb = load(path)

for case, tid, po, mat, qty, unit, ddate, img in rows(wb["Ticket Data"], 8):
    if case == "CF-10":                       # values as they appear on the ticket image
        qty, ddate = "1,200", "11 Nov 2026"
    submit_ticket(conn, {"ticket_id": tid, "po_ref": po, "material": mat, "quantity": qty,
                         "unit": unit, "delivery_date": ddate, "source_file": img}, case_id=case)

# One row per submission, joined with the ticket line, its invoice line and the PO plan.
query = """
SELECT s.submission_id, s.case_id, s.ticket_id, s.line_no, s.flag, s.all_flags, s.route, s.detail, s.created_at,
       t.po_ref, t.material, t.quantity, t.unit, t.delivery_date, t.source_file,
       i.invoice_id, i.invoice_date, i.po_ref AS inv_po, i.material AS inv_material,
       i.qty_billed, i.unit AS inv_unit,
       p.planned_qty, p.unit AS po_unit
FROM submissions s
LEFT JOIN tickets t  ON t.ticket_id = s.ticket_id AND t.line_no = s.line_no
LEFT JOIN invoices i ON i.invoice_id = COALESCE(s.invoice_id, t.invoice_id)
                    AND i.line_no = COALESCE(t.invoice_line, 1)
LEFT JOIN purchase_orders p ON p.po_ref = t.po_ref
ORDER BY s.submission_id
"""
data = [dict(r) for r in conn.execute(query) if r["route"] != "Awaiting invoice"]   # not in the PM's queue

# A blocked repeat is not stored again, so point it at the original accepted line for display.
for d in data:
    if d["route"] == "Block repeat":
        d["duplicate_of"] = next(x["case_id"] for x in data
                                 if x["ticket_id"] == d["ticket_id"] and x["route"] == "PM review")
        d["source_file"] = next(r[7] for r in rows(wb["Ticket Data"], 8) if r[0] == d["case_id"])

page = (HERE / "review_template.html").read_text(encoding="utf-8")
page = page.replace("__DATA__", json.dumps(data))
page = page.replace("__BUILT__", datetime.now().strftime("%d %b %Y, %I:%M %p"))
out = HERE / "review_page.html"
out.write_text(page, encoding="utf-8")
print(f"Wrote {out.name} with {len(data)} submissions.")
