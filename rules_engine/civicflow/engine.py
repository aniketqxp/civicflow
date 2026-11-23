"""CivicFlow rules engine: stores verified tickets in SQLite and checks them against invoices.

Hand-off for the AI extraction step (Aniket): call submit_ticket() once per ticket LINE with a dict like
    {"ticket_id": "DT-501", "line_no": 1, "po_ref": "PO-5001", "material": "PVC pipe 150 mm",
     "quantity": "60", "unit": "m", "delivery_date": "4 Nov 2026", "source_file": "CF-01_DT-501.png"}
Values can be strings as read from the ticket; they are cleaned (normalized) here.
line_no is optional (defaults to 1). Units like "tonne" or "pcs" are converted to the standard codes.

v02 changes: key is ticket_id + line_no; units are standardized (t, ea, m, ...).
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


def check_ticket(conn, t):
    """Return (flag, route, detail, invoice_line_row) for one cleaned ticket line."""
    # Rule 1: duplicate - this ticket line was already ACCEPTED (sent to PM review).
    # A held line does not block, so it can be corrected and resubmitted.
    if conn.execute("SELECT 1 FROM tickets WHERE ticket_id = ? AND line_no = ? AND route = 'PM review'",
                    (t["ticket_id"], t["line_no"])).fetchone():
        return ("Duplicate ticket", "Block repeat",
                f"{t['ticket_id']} line {t['line_no']} was already accepted. Not counted again.", None)

    # Rule 2: no invoice - nothing on any invoice references this ticket yet.
    inv, lines = find_invoice_line(conn, t)
    if not lines:
        return ("No invoice", "Hold",
                f"No invoice references {t['ticket_id']} yet. Resubmit when the invoice arrives.", None)

    # Rule 3: wrong material - no invoice line for this ticket bills the delivered item.
    if inv is None:
        billed = "; ".join(sorted({r["material"] for r in lines}))
        return ("Wrong material", "Hold",
                f"Ticket: {t['material']}. Invoice bills: {billed}.", lines[0])

    # Rule 4: wrong PO - ticket and invoice cite different purchase orders.
    if inv["po_ref"] != t["po_ref"]:
        return ("Wrong PO", "Hold",
                f"Ticket cites {t['po_ref']}. Invoice cites {inv['po_ref']}.", inv)

    # Rule 5: wrong unit - never compare 40 m with 40 ea (or tonnes with short tons).
    if clean_unit(inv["unit"]) != t["unit"]:
        return ("Wrong unit", "Hold",
                f"Ticket: {t['quantity']:g} {t['unit']}. Invoice: {inv['qty_billed']:g} {inv['unit']}.", inv)

    # Rule 6: over-invoiced - billed more than was accepted on the verified ticket.
    if inv["qty_billed"] > t["quantity"]:
        gap = inv["qty_billed"] - t["quantity"]
        return ("Over-invoiced", "Hold",
                f"Invoice: {inv['qty_billed']:g} {inv['unit']}. Accepted: {t['quantity']:g} {t['unit']}. "
                f"Flag {gap:g} {t['unit']}.", inv)

    return ("None", "PM review", f"{t['quantity']:g} {t['unit']} accepted and billed.", inv)


def submit_ticket(conn, raw, case_id=None):
    """Clean one ticket line, run the rules, store it and log the result.

    Every attempt is logged in submissions (audit trail).
    The tickets table keeps the LATEST version of each line with its route:
      - a repeat of an accepted line is not stored (the accepted quantity never changes)
      - a held line is replaced when it is corrected and resubmitted"""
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
    flag, route, detail, inv = check_ticket(conn, t)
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
        "INSERT INTO submissions (case_id, ticket_id, line_no, invoice_id, flag, route, detail, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (case_id, t["ticket_id"], t["line_no"], invoice_id, flag, route, detail, now))
    conn.commit()
    return {"submission_id": cur.lastrowid, "flag": flag, "route": route, "detail": detail}
