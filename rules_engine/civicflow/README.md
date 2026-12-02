# CivicFlow: SQLite database and rules engine (v04)

Stores verified delivery tickets in SQLite and checks each one against the supplier invoice.
Built and tested against Arpit's Sprint 5 test pack: 10/10 cases match the answer key,
plus 20 extra checks for multi-line tickets, late invoices, invoice line order, units, resubmissions, PO status, running totals and showing all failures.

## What changed in v04 (Professor Taran and Kevin's feedback, Nov 27)
- **All failures shown.** If a line has the wrong PO *and* is over-invoiced, the PM sees both at once,
  so the supplier fixes everything in one go. `submissions.all_flags` lists them; `flag` is the first.
- **Awaiting invoice** replaces "No invoice". Tickets usually arrive before invoices, so this is normal:
  these lines stay out of the PM queue and are rechecked when the invoice arrives.
- **PO before material,** and the PO must be open and approved (not closed, cancelled or pending).
- **Running total per PO.** Three invoices that each look fine can together bill more than the PO
  quantity; this is now flagged as "PO quantity exceeded".
- Tests: 10/10 answer-key cases + 20/20 extra checks (8 new for v04).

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

## Check order (v04)
Every check runs and **every failure is reported**; the first failure sets the status.

1. Duplicate ticket line (already accepted) -> Block repeat (nothing else checked)
2. Invoice received? If not -> **Awaiting invoice**: normal, kept out of the PM queue, rechecked
   automatically by `recheck_awaiting(conn)` once the invoice is loaded
3. PO valid: the PO exists (Unknown PO), is Open (PO not open), and the invoice cites the same PO (Wrong PO)
4. Material: an invoice line for this ticket bills the delivered material (Wrong material)
5. Units: 40 m is never compared with 40 ea (Wrong unit)
6. Over-invoiced: this invoice line bills more than was delivered
7. PO quantity exceeded: accepted lines on the PO plus this one bill more than the PO allows
8. No failures -> PM review

Coming in v04b (due Thursday): unit price vs PO, HST, remaining PO value, 1-2% tolerance for
weigh-ticket materials, check 7 (inspector's daily log).

## Assumptions (prototype)
- PO status values: Open (approved), Pending approval, Closed, Cancelled. The Sprint 5 test pack has
  no status column, so its POs load as Open.
- The running total counts only lines a PM can act on (PM review). Held lines are not counted until fixed.
- Credit notes are a future feature (separate flow, per Taran's feedback).

## Hand-off from AI extraction (Aniket)
Call `submit_ticket(conn, ticket)` once per ticket line with the extracted fields:
`ticket_id, line_no, po_ref, material, quantity, unit, delivery_date, source_file`.
`line_no` is optional (defaults to 1). Invoice line order does not need to match the ticket.
Values can be raw text from the ticket; "1,200" and "11 Nov 2026" are cleaned automatically.
