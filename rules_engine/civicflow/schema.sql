-- CivicFlow prototype database - v04: all failures shown, Awaiting invoice, PO status, cumulative PO quantity
-- Scope: compare verified delivery tickets with invoice records already in the prototype.

-- Purchase orders: what the city planned to buy (preloaded).
CREATE TABLE IF NOT EXISTS purchase_orders (
    po_ref        TEXT PRIMARY KEY,
    issue_date    TEXT NOT NULL,          -- ISO date, e.g. 2026-11-02
    material      TEXT NOT NULL,
    planned_qty   REAL NOT NULL,
    unit          TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'Open'  -- Open (approved), Pending approval, Closed, Cancelled
);

-- Invoice lines from the supplier (preloaded).
CREATE TABLE IF NOT EXISTS invoices (
    invoice_id    TEXT NOT NULL,
    line_no       INTEGER NOT NULL DEFAULT 1,  -- line number on the invoice (order can differ from the ticket)
    invoice_date  TEXT NOT NULL,
    ticket_ref    TEXT NOT NULL,          -- which delivery ticket the invoice is for
    po_ref        TEXT NOT NULL,          -- PO number written on the invoice
    material      TEXT NOT NULL,
    qty_billed    REAL NOT NULL,
    unit          TEXT NOT NULL,          -- standard code: m, ea, t (metric tonne), ton (US short ton), kg, m3, L
    PRIMARY KEY (invoice_id, line_no)
);

-- Verified delivery ticket lines: the LATEST version of each line and its result.
-- An accepted line (PM review) blocks repeats. A held line is replaced when resubmitted.
CREATE TABLE IF NOT EXISTS tickets (
    ticket_id     TEXT NOT NULL,
    line_no       INTEGER NOT NULL DEFAULT 1,
    po_ref        TEXT NOT NULL,
    material      TEXT NOT NULL,
    quantity      REAL NOT NULL,          -- accepted quantity after staff check
    unit          TEXT NOT NULL,
    delivery_date TEXT NOT NULL,
    source_file   TEXT,                   -- original ticket image, kept as evidence
    invoice_id    TEXT,                   -- invoice line it was matched to (by material)
    invoice_line  INTEGER,
    flag          TEXT NOT NULL,
    route         TEXT NOT NULL,          -- PM review, Hold or Awaiting invoice
    submitted_at  TEXT NOT NULL,
    PRIMARY KEY (ticket_id, line_no)
);

-- Every submission attempt and its rule-check result (audit trail).
CREATE TABLE IF NOT EXISTS submissions (
    submission_id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id       TEXT,
    ticket_id     TEXT NOT NULL,
    line_no       INTEGER NOT NULL DEFAULT 1,
    invoice_id    TEXT,
    flag          TEXT NOT NULL,          -- the FIRST failure (sets the status), or None
    all_flags     TEXT,                   -- EVERY failed check, separated by '; '
    route         TEXT NOT NULL,          -- PM review, Hold, Block repeat, Awaiting invoice
    detail        TEXT,                   -- one reason per failed check, separated by ' | '
    created_at    TEXT NOT NULL
);

-- Project manager decisions (used by the review screen; empty until a PM acts).
CREATE TABLE IF NOT EXISTS review_decisions (
    decision_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    submission_id INTEGER NOT NULL REFERENCES submissions(submission_id),
    decision      TEXT NOT NULL CHECK (decision IN ('Approve','Return','Reject')),
    reason        TEXT,
    reviewer      TEXT NOT NULL,
    decided_at    TEXT NOT NULL
);
