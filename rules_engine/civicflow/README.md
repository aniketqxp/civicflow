# CivicFlow: SQLite database and rules engine (Sprint 6)

Stores verified delivery tickets in SQLite and checks each one against the supplier invoice.
Built and tested against Arpit's Sprint 5 test pack: 10/10 cases match the answer key,
plus 5 extra checks for multi-line tickets, late invoices and unit names.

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

## Run it (Windows)
1. Install Python 3 from python.org (tick "Add Python to PATH").
2. Open Command Prompt in this folder and run:
   ```
   pip install openpyxl
   python run_tests.py
   ```
3. A `civicflow.db` file is created. Open it with "DB Browser for SQLite" to see the tables.

## Rule order
1. Duplicate ticket line -> Block repeat (the repeat is logged but not stored again)
2. No invoice -> Hold (logged, not stored, so it can be resubmitted later)
3. Wrong PO -> Hold
4. Wrong material -> Hold
5. Wrong unit -> Hold (40 m is never compared with 40 ea)
6. Over-invoiced -> Hold (billed more than accepted)
7. Otherwise -> PM review

## Hand-off from AI extraction (Aniket)
Call `submit_ticket(conn, ticket)` once per ticket line with the extracted fields:
`ticket_id, line_no, po_ref, material, quantity, unit, delivery_date, source_file`.
`line_no` is optional (defaults to 1). Invoice lines use the same `line_no` to say which ticket line they bill.
Values can be raw text from the ticket; "1,200" and "11 Nov 2026" are cleaned automatically.
