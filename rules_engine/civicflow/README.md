# CivicFlow: SQLite database and rules engine (Sprint 6)

Stores verified delivery tickets in SQLite and checks each one against the supplier invoice.
Built and tested against Arpit's Sprint 5 test pack: 10/10 cases match the answer key,
plus 12 extra checks for multi-line tickets, late invoices, invoice line order, units and resubmissions.

## What changed in v02 (from Aniket's testing)
- **Key is now ticket_id + line_no.** A ticket with two lines no longer gets line 2 blocked as a duplicate.
- **"No invoice" lines are not stored.** They are logged in the audit trail, but can be resubmitted
  once the invoice arrives instead of being blocked as a repeat.
- **Standard units.** The database stores short codes: `m, ea, t, kg, m3, L`.
  Extraction can send either form: "tonne"/"tonnes" -> `t`, "pcs"/"each" -> `ea`, "metres" -> `m`.

## Files
- `schema.sql`: database tables (purchase_orders, invoices, tickets, submissions, review_decisions)
- `engine.py`: cleans ticket values and runs the five rule checks
- `load_test_pack.py`: loads the purchase orders and invoices from the test pack
- `run_tests.py`: submits CF-01 to CF-10 in order and compares results with the answer key
- `build_review_page.py` + `review_template.html`: build the PM review page from the database
- `review_page.html`: the PM review page (open in a browser)

## PM review page (for the Kevin demo)
`review_page.html` is the screen a project manager sees. Double-click it to open in any browser
(no internet needed). It shows all 10 test cases with their check result, a side-by-side
ticket vs invoice comparison (the mismatch is highlighted), and Approve / Return / Reject.
A reason is required for every decision on a held ticket. Decisions appear in the audit trail
and can be downloaded as CSV. "Reset demo" clears them.

To rebuild it from the database after changing the engine: `python build_review_page.py`

## Run it (Windows)
1. Install Python 3 from python.org (tick "Add Python to PATH").
2. Open Command Prompt in this folder and run:
   ```
   pip install openpyxl
   python run_tests.py
   ```
3. A `civicflow.db` file is created. Open it with "DB Browser for SQLite" to see the tables.

## What changed in v03 (Aniket's second round)
- **Metric tonne vs short ton.** `t` (tonne, 1000 kg) and `ton` (US short ton, 907 kg) are different units,
  so "tonne" vs "tons" is flagged as Wrong unit instead of being treated as the same.
- **Invoice lines matched by material.** Within the same ticket, each ticket line is matched to the invoice
  line with the same material, so the invoice can list items in any order. No match -> Wrong material.
- **Held tickets can be resubmitted.** Only accepted lines (PM review) block a repeat. A line held for
  Wrong PO, Wrong material, Wrong unit, Over-invoiced or No invoice can be corrected and sent again.
  The tickets table keeps the latest version; every attempt stays in submissions (audit trail).

## Rule order
1. Duplicate ticket line (already accepted) -> Block repeat
2. No invoice -> Hold
3. Wrong material (no invoice line for this ticket bills that material) -> Hold
4. Wrong PO -> Hold
5. Wrong unit -> Hold (40 m is never compared with 40 ea)
6. Over-invoiced -> Hold (billed more than accepted)
7. Otherwise -> PM review

## Hand-off from AI extraction (Aniket)
Call `submit_ticket(conn, ticket)` once per ticket line with the extracted fields:
`ticket_id, line_no, po_ref, material, quantity, unit, delivery_date, source_file`.
`line_no` is optional (defaults to 1). Invoice line order does not need to match the ticket.
Values can be raw text from the ticket; "1,200" and "11 Nov 2026" are cleaned automatically.
