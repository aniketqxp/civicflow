"""Submit CF-01 to CF-10 in order and compare each result with Arpit's answer key."""
import sys
from load_test_pack import load, rows
from engine import submit_ticket, recheck_awaiting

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
# The extra tests use their own POs with room to spare, so the v04 cumulative check
# only fires where a test means it to.
conn.executemany("INSERT INTO purchase_orders (po_ref, issue_date, material, planned_qty, unit, status) "
                 "VALUES (?,?,?,?,?,?)", [
    ("PO-5101", "2026-11-02", "PVC pipe 150 mm", 1000, "m", "Open"),
    ("PO-5102", "2026-11-02", "Steel anchor bolt", 1000, "ea", "Open"),
    ("PO-5103", "2026-11-02", "Ductile iron pipe 200 mm", 100, "t", "Open"),
    ("PO-5104", "2026-11-02", "Granular A gravel", 500, "t", "Open"),
    ("PO-5105", "2026-11-02", "PVC pipe 150 mm", 100, "m", "Closed"),
    ("PO-5106", "2026-11-02", "PVC pipe 150 mm", 100, "m", "Open"),
])
extra_ok = 0
def check(label, got, want):
    global extra_ok
    ok = (got["flag"], got["route"]) == want
    extra_ok += ok
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {got['flag']} / {got['route']}")

# Bug 1: a ticket with two lines. Line 2 must NOT be blocked as a duplicate.
conn.execute("INSERT INTO invoices (invoice_id, line_no, invoice_date, ticket_ref, po_ref, material, qty_billed, unit) "
             "VALUES ('INV-8001',1,'2026-11-12','DT-601','PO-5101','PVC pipe 150 mm',20,'m'),"
             "('INV-8001',2,'2026-11-12','DT-601','PO-5102','Steel anchor bolt',30,'ea')")
base = {"ticket_id": "DT-601", "delivery_date": "12 Nov 2026", "source_file": "DT-601.png"}
check("DT-601 line 1", submit_ticket(conn, {**base, "line_no": 1, "po_ref": "PO-5101",
      "material": "PVC pipe 150 mm", "quantity": "20", "unit": "metres"}), ("None", "PM review"))
check("DT-601 line 2 (same ticket, new line)", submit_ticket(conn, {**base, "line_no": 2, "po_ref": "PO-5102",
      "material": "Steel anchor bolt", "quantity": "30", "unit": "pcs"}), ("None", "PM review"))
check("DT-601 line 2 sent again", submit_ticket(conn, {**base, "line_no": 2, "po_ref": "PO-5102",
      "material": "Steel anchor bolt", "quantity": "30", "unit": "pcs"}), ("Duplicate ticket", "Block repeat"))

# Bug 2: "No invoice" first, then the invoice arrives and the ticket is resubmitted.
late = {"ticket_id": "DT-602", "po_ref": "PO-5103", "material": "Ductile iron pipe 200 mm",
        "quantity": "15", "unit": "tonne", "delivery_date": "13 Nov 2026", "source_file": "DT-602.png"}
check("DT-602 before invoice", submit_ticket(conn, late), ("Awaiting invoice", "Awaiting invoice"))
conn.execute("INSERT INTO invoices (invoice_id, line_no, invoice_date, ticket_ref, po_ref, material, qty_billed, unit) "
             "VALUES ('INV-8002',1,'2026-11-14','DT-602','PO-5103','Ductile iron pipe 200 mm',15,'t')")
check("DT-602 resubmitted after invoice ('tonne' vs 't')", submit_ticket(conn, late), ("None", "PM review"))


# ---------- v03: Aniket's second round ----------
print("\nExtra checks (v03):")
def add_invoice(*rows):
    conn.executemany("INSERT INTO invoices (invoice_id, line_no, invoice_date, ticket_ref, po_ref, material, "
                     "qty_billed, unit) VALUES (?,?,?,?,?,?,?,?)", rows)

# Invoice lists the items in a DIFFERENT order from the ticket -> still matched by material.
add_invoice(("INV-8003", 1, "2026-11-15", "DT-603", "PO-5102", "Steel anchor bolt", 40, "ea"),
            ("INV-8003", 2, "2026-11-15", "DT-603", "PO-5101", "PVC pipe 150 mm", 25, "m"))
b = {"ticket_id": "DT-603", "delivery_date": "14 Nov 2026", "source_file": "DT-603.png"}
check("DT-603 line 1 pipe (invoice line 2)", submit_ticket(conn, {**b, "line_no": 1, "po_ref": "PO-5101",
      "material": "PVC pipe 150 mm", "quantity": 25, "unit": "m"}), ("None", "PM review"))
check("DT-603 line 2 bolts (invoice line 1)", submit_ticket(conn, {**b, "line_no": 2, "po_ref": "PO-5102",
      "material": "Steel anchor bolt", "quantity": 40, "unit": "ea"}), ("None", "PM review"))
check("DT-603 line 3 not on invoice", submit_ticket(conn, {**b, "line_no": 3, "po_ref": "PO-5103",
      "material": "Ductile iron pipe 200 mm", "quantity": 5, "unit": "m"}), ("Wrong material", "Hold"))

# Metric tonne vs US short ton -> Wrong unit (never treated as the same).
add_invoice(("INV-8004", 1, "2026-11-15", "DT-604", "PO-5104", "Granular A gravel", 20, "tons"))
check("DT-604 'tonne' vs 'tons'", submit_ticket(conn, {"ticket_id": "DT-604", "po_ref": "PO-5104",
      "material": "Granular A gravel", "quantity": 20, "unit": "tonne", "delivery_date": "15 Nov 2026"}),
      ("Wrong unit", "Hold"))

# A held ticket (Wrong PO) is corrected and resubmitted -> accepted, not blocked.
add_invoice(("INV-8005", 1, "2026-11-16", "DT-605", "PO-5101", "PVC pipe 150 mm", 10, "m"))
bad = {"ticket_id": "DT-605", "po_ref": "PO-5009", "material": "PVC pipe 150 mm", "quantity": 10,
       "unit": "m", "delivery_date": "16 Nov 2026"}
check("DT-605 first try (wrong PO)", submit_ticket(conn, bad), ("Wrong PO", "Hold"))
check("DT-605 corrected and resubmitted", submit_ticket(conn, {**bad, "po_ref": "PO-5101"}), ("None", "PM review"))
check("DT-605 sent again after acceptance", submit_ticket(conn, {**bad, "po_ref": "PO-5101"}),
      ("Duplicate ticket", "Block repeat"))

# ---------- v04: Professor Taran and Kevin's feedback ----------
print("\nExtra checks (v04):")
def check_all(label, got, want_flags, want_route):
    """Every failed check must be reported, in order, and the first one sets the route."""
    global extra_ok
    ok = got["all_flags"] == want_flags and got["route"] == want_route
    extra_ok += ok
    print(f"  {'PASS' if ok else 'FAIL'}  {label}: {'; '.join(got['all_flags'])} / {got['route']}")

# Two problems on one line: the PM sees both, so the supplier fixes everything in one go.
add_invoice(("INV-8101", 1, "2026-11-17", "DT-701", "PO-5101", "Steel anchor bolt", 50, "ea"))
check_all("DT-701 wrong PO AND over-invoiced, both shown",
          submit_ticket(conn, {"ticket_id": "DT-701", "po_ref": "PO-5102", "material": "Steel anchor bolt",
                               "quantity": 40, "unit": "ea", "delivery_date": "17 Nov 2026"}),
          ["Wrong PO", "Over-invoiced"], "Hold")

# PO is checked before material: wrong PO is reported first, wrong material second.
add_invoice(("INV-8102", 1, "2026-11-17", "DT-702", "PO-5102", "Steel anchor bolt", 5, "ea"))
check_all("DT-702 PO checked before material",
          submit_ticket(conn, {"ticket_id": "DT-702", "po_ref": "PO-5101", "material": "Gate valve 150 mm",
                               "quantity": 5, "unit": "ea", "delivery_date": "17 Nov 2026"}),
          ["Wrong PO", "Wrong material"], "Hold")

# A closed PO, and a PO that doesn't exist.
add_invoice(("INV-8103", 1, "2026-11-18", "DT-703", "PO-5105", "PVC pipe 150 mm", 10, "m"),
            ("INV-8104", 1, "2026-11-18", "DT-704", "PO-5999", "PVC pipe 150 mm", 10, "m"))
check_all("DT-703 PO is closed",
          submit_ticket(conn, {"ticket_id": "DT-703", "po_ref": "PO-5105", "material": "PVC pipe 150 mm",
                               "quantity": 10, "unit": "m", "delivery_date": "18 Nov 2026"}),
          ["PO not open"], "Hold")
check_all("DT-704 PO not in records",
          submit_ticket(conn, {"ticket_id": "DT-704", "po_ref": "PO-5999", "material": "PVC pipe 150 mm",
                               "quantity": 10, "unit": "m", "delivery_date": "18 Nov 2026"}),
          ["Unknown PO"], "Hold")

# Running total: 70 m then 50 m each look fine, but together bill 120 m on a 100 m PO.
add_invoice(("INV-8105", 1, "2026-11-19", "DT-705", "PO-5106", "PVC pipe 150 mm", 70, "m"),
            ("INV-8106", 1, "2026-11-20", "DT-706", "PO-5106", "PVC pipe 150 mm", 50, "m"))
check_all("DT-705 first 70 m on a 100 m PO",
          submit_ticket(conn, {"ticket_id": "DT-705", "po_ref": "PO-5106", "material": "PVC pipe 150 mm",
                               "quantity": 70, "unit": "m", "delivery_date": "19 Nov 2026"}),
          ["None"], "PM review")
check_all("DT-706 next 50 m takes the PO to 120 m",
          submit_ticket(conn, {"ticket_id": "DT-706", "po_ref": "PO-5106", "material": "PVC pipe 150 mm",
                               "quantity": 50, "unit": "m", "delivery_date": "20 Nov 2026"}),
          ["PO quantity exceeded"], "Hold")

# Awaiting invoice stays out of the PM queue, then is rechecked when the invoice lands.
wait = {"ticket_id": "DT-707", "po_ref": "PO-5101", "material": "PVC pipe 150 mm", "quantity": 15,
        "unit": "m", "delivery_date": "21 Nov 2026"}
check_all("DT-707 no invoice yet", submit_ticket(conn, wait), ["Awaiting invoice"], "Awaiting invoice")
add_invoice(("INV-8107", 1, "2026-11-23", "DT-707", "PO-5101", "PVC pipe 150 mm", 15, "m"))
rechecked = [x for x in recheck_awaiting(conn)]
check_all("DT-707 rechecked automatically when the invoice arrives",
          rechecked[-1] if rechecked else {"all_flags": ["(not rechecked)"], "route": ""},
          ["None"], "PM review")

print(f"\n{extra_ok}/20 extra checks pass.")
