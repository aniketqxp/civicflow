"""CivicFlow rules engine: stores verified tickets in SQLite and checks them against invoices.

Hand-off for the AI extraction step (Aniket): call submit_ticket() once per ticket LINE with a dict like
    {"ticket_id": "DT-501", "line_no": 1, "po_ref": "PO-5001", "material": "PVC pipe 150 mm",
     "quantity": "60", "unit": "m", "delivery_date": "4 Nov 2026", "source_file": "CF-01_DT-501.png"}
Values can be strings as read from the ticket; they are cleaned (normalized) here.
line_no is optional (defaults to 1). Units like "tonne" or "pcs" are converted to the standard codes.

v02 changes: key is ticket_id + line_no; "No invoice" lines are not stored, so they can be
resubmitted once the invoice arrives; units are standardized (t, ea, m, ...).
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
    "t": "t", "tonne": "t", "tonnes": "t", "ton": "t", "tons": "t", "mt": "t",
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

def check_ticket(conn, t):
    """Return (flag, route, detail, invoice_id) for one cleaned ticket."""
    # Rule 1: duplicate - the same ticket line was already accepted.
    if conn.execute("SELECT 1 FROM tickets WHERE ticket_id = ? AND line_no = ?",
                    (t["ticket_id"], t["line_no"])).fetchone():
        return ("Duplicate ticket", "Block repeat",
                f"{t['ticket_id']} line {t['line_no']} was already submitted. Not counted again.", None)

    # Find the invoice line for this ticket line.
    inv = conn.execute("SELECT * FROM invoices WHERE ticket_ref = ? AND line_no = ?",
                       (t["ticket_id"], t["line_no"])).fetchone()
    if inv is None:
        return ("No invoice", "Hold",
                f"No invoice line references {t['ticket_id']} line {t['line_no']} yet. "
                "Resubmit when the invoice arrives.", None)

    # Rule 2: wrong PO - ticket and invoice cite different purchase orders.
    if inv["po_ref"] != t["po_ref"]:
        return ("Wrong PO", "Hold",
                f"Ticket cites {t['po_ref']}. Invoice cites {inv['po_ref']}.", inv["invoice_id"])

    # Rule 3: wrong material - billed item differs from the delivered item.
    if clean_text(inv["material"]).lower() != t["material"].lower():
        return ("Wrong material", "Hold",
                f"Ticket: {t['material']}. Invoice: {inv['material']}.", inv["invoice_id"])

    # Rule 4: wrong unit - never compare 40 m with 40 ea.
    if clean_unit(inv["unit"]) != t["unit"]:
        return ("Wrong unit", "Hold",
                f"Ticket: {t['quantity']:g} {t['unit']}. Invoice: {inv['qty_billed']:g} {inv['unit']}.",
                inv["invoice_id"])

    # Rule 5: over-invoiced - billed more than was accepted on the verified ticket.
    if inv["qty_billed"] > t["quantity"]:
        gap = inv["qty_billed"] - t["quantity"]
        return ("Over-invoiced", "Hold",
                f"Invoice: {inv['qty_billed']:g} {inv['unit']}. Accepted: {t['quantity']:g} {t['unit']}. "
                f"Flag {gap:g} {t['unit']}.", inv["invoice_id"])

    return ("None", "PM review",
            f"{t['quantity']:g} {t['unit']} accepted and billed.", inv["invoice_id"])


def submit_ticket(conn, raw, case_id=None):
    """Clean one ticket line, run the rules, store it and log the result.

    Not stored: repeats (so the accepted quantity never changes) and "No invoice" lines
    (so they can be resubmitted when the invoice arrives). Every attempt is still logged."""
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
    flag, route, detail, invoice_id = check_ticket(conn, t)

    if flag not in ("Duplicate ticket", "No invoice"):
        conn.execute(
            "INSERT INTO tickets (ticket_id, line_no, po_ref, material, quantity, unit, "
            "delivery_date, source_file, submitted_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (t["ticket_id"], t["line_no"], t["po_ref"], t["material"], t["quantity"], t["unit"],
             t["delivery_date"], t["source_file"], now))
    cur = conn.execute(
        "INSERT INTO submissions (case_id, ticket_id, line_no, invoice_id, flag, route, detail, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (case_id, t["ticket_id"], t["line_no"], invoice_id, flag, route, detail, now))
    conn.commit()
    return {"submission_id": cur.lastrowid, "flag": flag, "route": route, "detail": detail}
