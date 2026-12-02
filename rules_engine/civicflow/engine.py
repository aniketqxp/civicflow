"""CivicFlow rules engine: stores verified tickets in SQLite and checks them against invoices.

Hand-off for the AI extraction step (Aniket): call submit_ticket() once per ticket LINE with a dict like
    {"ticket_id": "DT-501", "line_no": 1, "po_ref": "PO-5001", "material": "PVC pipe 150 mm",
     "quantity": "60", "unit": "m", "delivery_date": "4 Nov 2026", "source_file": "CF-01_DT-501.png"}
Values can be strings as read from the ticket; they are cleaned (normalized) here.
line_no is optional (defaults to 1). Units like "tonne" or "pcs" are converted to the standard codes.

v02 changes: key is ticket_id + line_no; units are standardized (t, ea, m, ...).
v04 changes (from Professor Taran and Kevin's feedback, Nov 27):
  - Every failed check is reported, not just the first. The first one still sets the status.
  - "No invoice" is now "Awaiting invoice": normal, kept out of the PM queue, and rechecked
    automatically when the invoice arrives (recheck_awaiting).
  - The PO is checked before the material: the PO must exist and be Open (not closed,
    cancelled or pending approval), and the invoice must cite the same PO as the ticket.
  - Cumulative check: the running total billed on a PO (accepted lines + this one) must
    not exceed the PO quantity, even when each invoice looks fine on its own.
v03 changes (from Aniket's testing):
  - "ton" (US short ton, 907 kg) is kept separate from "t" (metric tonne, 1000 kg) -> Wrong unit.
  - Invoice lines are matched to ticket lines by MATERIAL within the same ticket, so the
    invoice can list items in any order. No matching material -> Wrong material.
  - Only accepted lines (PM review) block a repeat. A held line (Wrong PO, Wrong material,
    Wrong unit, Over-invoiced, No invoice) can be corrected and resubmitted.
"""
import sqlite3
from datetime import datetime, date
from pathlib import Path

DB_PATH = Path(__file__).with_name("civicflow.db")
SCHEMA = Path(__file__).with_name("schema.sql")


def connect(db_path=DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row          # lets us read columns by name, e.g. row["unit"]
    conn.executescript(SCHEMA.read_text())
    return conn


# ---------- cleaning (normalizing) values read from a ticket ----------

def clean_quantity(value):
    """'1,200' -> 1200.0, '12.5' -> 12.5, 60 -> 60.0"""
    return float(str(value).replace(",", "").strip())


def clean_date(value):
    """'11 Nov 2026' or '2026-11-11' or a date object -> '2026-11-11'"""
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    raise ValueError(f"Unrecognised date: {value!r}")


# Standard unit codes. Anything on the left is converted to the code on the right.
UNIT_ALIASES = {
    "m": "m", "metre": "m", "metres": "m", "meter": "m", "meters": "m", "lm": "m",
    "ea": "ea", "each": "ea", "pc": "ea", "pcs": "ea", "piece": "ea", "pieces": "ea", "unit": "ea", "units": "ea",
    # metric tonne (1000 kg) and US short ton (907 kg) are DIFFERENT units - never merged
    "t": "t", "tonne": "t", "tonnes": "t", "metric ton": "t", "metric tons": "t", "mt": "t",
    "ton": "ton", "tons": "ton", "short ton": "ton", "short tons": "ton", "tn": "ton",
    "kg": "kg", "kgs": "kg", "kilogram": "kg", "kilograms": "kg",
    "m3": "m3", "m³": "m3", "cubic metre": "m3", "cubic meter": "m3", "cu m": "m3",
    "l": "L", "litre": "L", "litres": "L", "liter": "L", "liters": "L",
}


def clean_unit(value):
    """'tonne' -> 't', 'pcs' -> 'ea', 'M' -> 'm'. Unknown units are kept as typed (and will fail the unit check)."""
    text = " ".join(str(value).split()).rstrip(".")
    return UNIT_ALIASES.get(text.lower(), text)


def clean_line(value):
    """Ticket line number; missing -> 1."""
    return int(value) if value not in (None, "") else 1


def clean_text(value):
    """Trim spaces so 'PVC pipe 150 mm ' matches 'PVC pipe 150 mm'."""
    return " ".join(str(value).split())


# ---------- rule checks ----------

def find_invoice_line(conn, t):
    """Pick the invoice line for this ticket line by material, within the same ticket.

    Returns (line, all_lines). line is None if no invoice line has the same material.
    If two lines share a material, prefer the one with the same line number,
    then one that is not already used by another accepted ticket line."""
    lines = conn.execute("SELECT * FROM invoices WHERE ticket_ref = ? ORDER BY invoice_id, line_no",
                         (t["ticket_id"],)).fetchall()
    same = [r for r in lines if clean_text(r["material"]).lower() == t["material"].lower()]
    if not same:
        return None, lines
    used = {(r["invoice_id"], r["invoice_line"]) for r in conn.execute(
        "SELECT invoice_id, invoice_line FROM tickets WHERE ticket_id = ? AND line_no != ? "
        "AND route = 'PM review'", (t["ticket_id"], t["line_no"]))}
    same.sort(key=lambda r: (r["line_no"] != t["line_no"], (r["invoice_id"], r["line_no"]) in used))
    return same[0], lines


# The order checks are reported in. The first failure sets the status.
CHECK_ORDER = ["Duplicate ticket", "Awaiting invoice", "Unknown PO", "PO not open", "Wrong PO",
               "Wrong material", "Wrong unit", "Over-invoiced", "PO quantity exceeded"]


def fallback_invoice_line(t, lines):
    """When no invoice line bills the same material, the line to compare the PO with:
    the line with the same line number, or the only line on the invoice. Otherwise None."""
    same_no = [r for r in lines if r["line_no"] == t["line_no"]]
    if same_no:
        return same_no[0]
    return lines[0] if len(lines) == 1 else None


def billed_so_far(conn, po_ref, material, t):
    """Quantity already billed on this PO and material by ACCEPTED ticket lines (not this one)."""
    row = conn.execute(
        "SELECT COALESCE(SUM(i.qty_billed), 0) FROM tickets k "
        "JOIN invoices i ON i.invoice_id = k.invoice_id AND i.line_no = k.invoice_line "
        "WHERE k.route = 'PM review' AND i.po_ref = ? AND LOWER(i.material) = LOWER(?) "
        "AND NOT (k.ticket_id = ? AND k.line_no = ?)",
        (po_ref, material, t["ticket_id"], t["line_no"])).fetchone()
    return row[0]


def check_ticket(conn, t):
    """Run every check on one cleaned ticket line.

    Returns (failures, invoice_line_row). failures is a list of (flag, reason) in CHECK_ORDER;
    an empty list means the line passed every check."""
    # Check 1: duplicate - this ticket line was already ACCEPTED. Nothing else is checked.
    if conn.execute("SELECT 1 FROM tickets WHERE ticket_id = ? AND line_no = ? AND route = 'PM review'",
                    (t["ticket_id"], t["line_no"])).fetchone():
        return [("Duplicate ticket",
                 f"{t['ticket_id']} line {t['line_no']} was already accepted. Not counted again.")], None

    # Check 2: invoice received? If not, this is normal: wait for it, outside the PM's queue.
    inv, lines = find_invoice_line(conn, t)
    if not lines:
        return [("Awaiting invoice",
                 f"No invoice for {t['ticket_id']} yet. Rechecked automatically when it arrives.")], None

    failures = []

    # Check 3: PO valid - it exists, it is open and approved, and the invoice cites the same PO.
    po = conn.execute("SELECT * FROM purchase_orders WHERE po_ref = ?", (t["po_ref"],)).fetchone()
    if po is None:
        failures.append(("Unknown PO", f"{t['po_ref']} is not in the PO records."))
    elif po["status"] != "Open":
        failures.append(("PO not open", f"{t['po_ref']} is {po['status']}, so nothing can be billed to it."))
    compare = inv if inv is not None else fallback_invoice_line(t, lines)
    if compare is not None and compare["po_ref"] != t["po_ref"]:
        failures.append(("Wrong PO", f"Ticket cites {t['po_ref']}. Invoice cites {compare['po_ref']}."))

    # Check 4: material - some invoice line for this ticket must bill the delivered material.
    if inv is None:
        billed = "; ".join(sorted({r["material"] for r in lines}))
        failures.append(("Wrong material", f"Ticket: {t['material']}. Invoice bills: {billed}."))
        return failures, compare            # no matching line, so units and quantities can't be compared

    # Check 5: units - never compare 40 m with 40 ea (or tonnes with short tons).
    if clean_unit(inv["unit"]) != t["unit"]:
        failures.append(("Wrong unit",
                         f"Ticket: {t['quantity']:g} {t['unit']}. Invoice: {inv['qty_billed']:g} {inv['unit']}."))
        return failures, inv                # quantities in different units can't be compared

    # Check 6: over-invoiced - this invoice line bills more than was delivered.
    if inv["qty_billed"] > t["quantity"]:
        gap = inv["qty_billed"] - t["quantity"]
        failures.append(("Over-invoiced",
                         f"Invoice: {inv['qty_billed']:g} {inv['unit']}. Accepted: {t['quantity']:g} {t['unit']}. "
                         f"Flag {gap:g} {t['unit']}."))

    # Check 6b: cumulative - all accepted lines on the invoice's PO plus this one must fit the PO.
    inv_po = conn.execute("SELECT * FROM purchase_orders WHERE po_ref = ?", (inv["po_ref"],)).fetchone()
    if inv_po is not None and clean_unit(inv_po["unit"]) == t["unit"]:
        total = billed_so_far(conn, inv["po_ref"], inv["material"], t) + inv["qty_billed"]
        if total > inv_po["planned_qty"]:
            failures.append(("PO quantity exceeded",
                             f"Billed on {inv['po_ref']} so far, including this line: {total:g} {t['unit']}. "
                             f"PO allows {inv_po['planned_qty']:g} {t['unit']}. "
                             f"Over by {total - inv_po['planned_qty']:g} {t['unit']}."))
    return failures, inv


def route_for(failures):
    """The first failure sets the status the PM sees."""
    if not failures:
        return "None", "PM review"
    first = failures[0][0]
    if first == "Duplicate ticket":
        return first, "Block repeat"
    if first == "Awaiting invoice":
        return first, "Awaiting invoice"
    return first, "Hold"


def submit_ticket(conn, raw, case_id=None):
    """Clean one ticket line, run every check, store it and log the result.

    Every attempt is logged in submissions (audit trail), with ALL failed checks.
    The tickets table keeps the LATEST version of each line with its route:
      - a repeat of an accepted line is not stored (the accepted quantity never changes)
      - a held or awaiting line is replaced when it is corrected or rechecked"""
    t = {
        "ticket_id": clean_text(raw["ticket_id"]),
        "line_no": clean_line(raw.get("line_no")),
        "po_ref": clean_text(raw["po_ref"]),
        "material": clean_text(raw["material"]),
        "quantity": clean_quantity(raw["quantity"]),
        "unit": clean_unit(raw["unit"]),
        "delivery_date": clean_date(raw["delivery_date"]),
        "source_file": raw.get("source_file"),
    }
    now = datetime.now().isoformat(timespec="seconds")
    failures, inv = check_ticket(conn, t)
    flag, route = route_for(failures)
    all_flags = "; ".join(f for f, _ in failures) or "None"
    detail = " | ".join(r for _, r in failures) or f"{t['quantity']:g} {t['unit']} accepted and billed."
    invoice_id = inv["invoice_id"] if inv is not None else None
    invoice_line = inv["line_no"] if inv is not None else None

    if flag != "Duplicate ticket":
        conn.execute(
            "INSERT OR REPLACE INTO tickets (ticket_id, line_no, po_ref, material, quantity, unit, "
            "delivery_date, source_file, invoice_id, invoice_line, flag, route, submitted_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (t["ticket_id"], t["line_no"], t["po_ref"], t["material"], t["quantity"], t["unit"],
             t["delivery_date"], t["source_file"], invoice_id, invoice_line, flag, route, now))
    cur = conn.execute(
        "INSERT INTO submissions (case_id, ticket_id, line_no, invoice_id, flag, all_flags, route, detail, "
        "created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (case_id, t["ticket_id"], t["line_no"], invoice_id, flag, all_flags, route, detail, now))
    conn.commit()
    return {"submission_id": cur.lastrowid, "flag": flag, "all_flags": all_flags.split("; "),
            "route": route, "detail": detail}


def recheck_awaiting(conn):
    """Recheck every 'Awaiting invoice' line whose invoice has now arrived. Call after loading invoices.
    Returns the results, one per line rechecked."""
    waiting = conn.execute(
        "SELECT * FROM tickets k WHERE k.route = 'Awaiting invoice' "
        "AND EXISTS (SELECT 1 FROM invoices i WHERE i.ticket_ref = k.ticket_id)").fetchall()
    return [submit_ticket(conn, dict(row), case_id="recheck") for row in waiting]
