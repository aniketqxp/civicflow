"""Submit CF-01 to CF-10 in order and compare each result with Arpit's answer key."""
import sys
from load_test_pack import load, rows
from engine import submit_ticket

path = sys.argv[1] if len(sys.argv) > 1 else "CivicFlow_Sprint5_Test_Pack.xlsx"
conn, wb = load(path)

key = {r[0]: (r[8], r[9]) for r in rows(wb["Answer Key"], 11)}
passed = 0
print(f"{'Case':6} {'Ticket':7} {'Expected':28} {'Got':28} Result")
for case, tid, po, mat, qty, unit, ddate, img in rows(wb["Ticket Data"], 8):
    if case == "CF-10":                       # mimic how the ticket image shows these values
        qty, ddate = "1,200", "11 Nov 2026"
    res = submit_ticket(conn, {"ticket_id": tid, "po_ref": po, "material": mat, "quantity": qty,
                               "unit": unit, "delivery_date": ddate, "source_file": img}, case_id=case)
    exp_flag, exp_route = key[case]
    ok = (res["flag"], res["route"]) == (exp_flag, exp_route)
    passed += ok
    print(f"{case:6} {tid:7} {exp_flag+' / '+exp_route:28} {res['flag']+' / '+res['route']:28} "
          f"{'PASS' if ok else 'FAIL'}")

print(f"\n{passed}/10 cases match the answer key.")
dup = conn.execute("SELECT quantity FROM tickets WHERE ticket_id='DT-501'").fetchone()[0]
print(f"DT-501 accepted quantity after the repeat: {dup:g} m (should stay 60).")


# ---------- extra checks for Aniket's two bugs + unit names (v02) ----------
print("\nExtra checks (v02):")
extra_ok = 0
def check(label, got, want):
    global extra_ok
    ok = (got["flag"], got["route"]) == want
    extra_ok += ok
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got['flag']} / {got['route']}")

# Bug 1: a ticket with two lines. Line 2 must NOT be blocked as a duplicate.
conn.execute("INSERT INTO invoices (invoice_id, line_no, invoice_date, ticket_ref, po_ref, material, qty_billed, unit) "
             "VALUES ('INV-8001',1,'2026-11-12','DT-601','PO-5001','PVC pipe 150 mm',20,'m'),"
             "('INV-8001',2,'2026-11-12','DT-601','PO-5002','Steel anchor bolt',30,'ea')")
base = {"ticket_id": "DT-601", "delivery_date": "12 Nov 2026", "source_file": "DT-601.png"}
check("DT-601 line 1", submit_ticket(conn, {**base, "line_no": 1, "po_ref": "PO-5001",
      "material": "PVC pipe 150 mm", "quantity": "20", "unit": "metres"}), ("None", "PM review"))
check("DT-601 line 2 (same ticket, new line)", submit_ticket(conn, {**base, "line_no": 2, "po_ref": "PO-5002",
      "material": "Steel anchor bolt", "quantity": "30", "unit": "pcs"}), ("None", "PM review"))
check("DT-601 line 2 sent again", submit_ticket(conn, {**base, "line_no": 2, "po_ref": "PO-5002",
      "material": "Steel anchor bolt", "quantity": "30", "unit": "pcs"}), ("Duplicate ticket", "Block repeat"))

# Bug 2: "No invoice" first, then the invoice arrives and the ticket is resubmitted.
late = {"ticket_id": "DT-602", "po_ref": "PO-5003", "material": "Ductile iron pipe 200 mm",
        "quantity": "15", "unit": "tonne", "delivery_date": "13 Nov 2026", "source_file": "DT-602.png"}
check("DT-602 before invoice", submit_ticket(conn, late), ("No invoice", "Hold"))
conn.execute("INSERT INTO invoices (invoice_id, line_no, invoice_date, ticket_ref, po_ref, material, qty_billed, unit) "
             "VALUES ('INV-8002',1,'2026-11-14','DT-602','PO-5003','Ductile iron pipe 200 mm',15,'t')")
check("DT-602 resubmitted after invoice ('tonne' vs 't')", submit_ticket(conn, late), ("None", "PM review"))

print(f"\n{extra_ok}/5 extra checks pass.")
