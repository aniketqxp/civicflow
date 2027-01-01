"""Hand an ExtractionResult to Vasudev's rules engine (rules_engine/civicflow/engine.py).

One call to engine.submit_ticket() per ticket line. Field names map like this:

    source_ticket_id -> ticket_id      po_number -> po_ref     item -> material
    quantity         -> quantity       unit      -> unit       date -> delivery_date
    line_no          -> line_no   (engine v02 keys tickets on ticket_id + line_no)

"AI drafts, rules check, people approve": this module never decides anything. It only
runs when a person presses Submit after checking the fields, and the engine's best
outcome is "PM review" (a human decision), never an approval.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from .review import FIELD_REVIEWS_SQL, apply_review
from .schema import ExtractionResult, TicketLine

ROOT = Path(__file__).resolve().parents[1]
ENGINE_DIR = ROOT / "rules_engine" / "civicflow"
DEMO_DB = ROOT / "runs" / "civicflow_demo.db"   # Vasudev's own civicflow.db is left alone

FIELD_MAP = {"source_ticket_id": "ticket_id", "po_number": "po_ref", "item": "material",
             "quantity": "quantity", "unit": "unit", "date": "delivery_date"}


def _load(name: str):
    """Import a module from the engine folder by path (its 'engine' name is too generic for sys.path)."""
    spec = importlib.util.spec_from_file_location(f"civicflow_rules_{name}", ENGINE_DIR / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


engine = _load("engine")


def ticket_dict(line: TicketLine, source_file: str) -> dict:
    """The dict submit_ticket() expects. Raises ValueError if a field is missing."""
    out, missing = {"source_file": source_file, "line_no": line.line_no}, []
    for ours, theirs in FIELD_MAP.items():
        f = getattr(line, ours)
        v = f.value if f.value is not None else f.raw   # normalized value, else exactly what was read
        if v is None or str(v).strip() == "":
            missing.append(ours)
        out[theirs] = v
    if missing:
        raise ValueError(f"line {line.line_no}: missing {', '.join(missing)}")
    return out


def connect(db_path: Path = DEMO_DB):
    """Open the demo database, loading Arpit's POs and invoices the first time."""
    if not db_path.exists():
        db_path.parent.mkdir(parents=True, exist_ok=True)
        loader = _load_test_pack_loader()
        conn = engine.connect(db_path)
        loader(conn, ENGINE_DIR / "CivicFlow_Sprint5_Test_Pack.xlsx")
        return conn
    conn = engine.connect(db_path)
    # Upgrade demo databases created by earlier UI versions. CREATE TABLE IF NOT
    # EXISTS does not add columns, so the current rules engine would otherwise fail
    # with an HTML 500 response when it queries route or writes the new audit fields.
    migrations = {
        "tickets": {
            "invoice_id": "TEXT", "invoice_line": "INTEGER", "flag": "TEXT NOT NULL DEFAULT 'None'",
            "route": "TEXT NOT NULL DEFAULT 'Hold'",
        },
        "submissions": {"all_flags": "TEXT NOT NULL DEFAULT ''"},
    }
    for table, columns in migrations.items():
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for column, definition in columns.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")
    conn.commit()
    return conn


def _load_test_pack_loader():
    """Same rows as Vasudev's load_test_pack.load() (v02), but into our DB path instead of his."""
    from openpyxl import load_workbook

    def rows(sheet, ncols):
        for r in sheet.iter_rows(min_row=6, max_col=ncols, values_only=True):
            if not r[0] or not str(r[0]).strip()[:2].isalpha() or " " in str(r[0]).strip():
                break
            yield r

    def load(conn, xlsx):
        wb = load_workbook(xlsx, data_only=True)
        c = engine
        for po, issued, mat, qty, unit in rows(wb["Purchase Orders"], 5):
            conn.execute("INSERT INTO purchase_orders (po_ref, issue_date, material, planned_qty, unit) "
                         "VALUES (?,?,?,?,?)",
                         (po, c.clean_date(issued), c.clean_text(mat), c.clean_quantity(qty), c.clean_unit(unit)))
        for inv, idate, tref, po, mat, qty, unit in rows(wb["Invoices"], 7):   # test pack: one line per invoice
            conn.execute("INSERT INTO invoices (invoice_id, line_no, invoice_date, ticket_ref, po_ref, "
                         "material, qty_billed, unit) VALUES (?,?,?,?,?,?,?,?)",
                         (inv, 1, c.clean_date(idate), tref, po, c.clean_text(mat), c.clean_quantity(qty),
                          c.clean_unit(unit)))
        conn.commit()
    return load


class _DeferredCommit:
    """engine.submit_ticket() commits after every line. This holds those commits back so a
    whole ticket, with its review records, is saved or not saved as one unit."""

    def __init__(self, conn):
        self._conn = conn

    def __getattr__(self, name):
        return getattr(self._conn, name)

    def commit(self):
        pass


def submit(conn, result: ExtractionResult, source_file: str | None = None,
           review: dict | None = None) -> list[dict]:
    """Submit every line of one ticket. Returns one engine result per line.

    With `review` (see review.py) every flagged field must be confirmed or corrected first;
    corrections replace the AI value, and each field's AI vs final value goes to field_reviews.
    """
    src = source_file or result.source_file
    if not result.lines:
        raise ValueError("no ticket lines were extracted")
    records = apply_review(result, review) if review is not None else None
    flagged = [[n for n, f in ln.fields().items() if f.needs_review] for ln in result.lines]
    edited = {(r["line_index"], r["field_name"]) for r in records or [] if r["action"] == "edited"}
    tickets = [ticket_dict(line, src) for line in result.lines]   # check every line before sending any
    for t in tickets:   # the engine raises on these; find out before any line is written
        engine.clean_quantity(t["quantity"])
        engine.clean_date(t["delivery_date"])
    if records is not None:
        conn.executescript(FIELD_REVIEWS_SQL)
    out = []
    try:
        for i, (line, t) in enumerate(zip(result.lines, tickets)):
            res = engine.submit_ticket(_DeferredCommit(conn), t)
            for r in (records or []):
                if r["line_index"] == i:
                    conn.execute("INSERT INTO field_reviews (submission_id, ticket_id, line_no, field_name, ai_raw, "
                                 "ai_value, ai_confidence, ai_flagged, action, final_value, reviewed_at) "
                                 "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                                 (res["submission_id"], str(t["ticket_id"]), line.line_no, r["field_name"],
                                  r["ai_raw"], r["ai_value"], r["ai_confidence"], r["ai_flagged"], r["action"],
                                  r["final_value"], r["reviewed_at"]))
            out.append({"line_no": line.line_no, "ticket_id": t["ticket_id"], "sent": t,
                        "flagged_fields": flagged[i],
                        "edited_fields": [n for (j, n) in sorted(edited) if j == i], **res})
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return out
