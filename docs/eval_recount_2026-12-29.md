# Ticket and inspector-log evals: replay refresh, 29 December 2026

**These are REPLAY runs, not live ones.** The current parser re-read saved Azure responses; Azure was
not called. The figures say nothing new about the Azure service. `runs/20261112T213257Z/` and
`docs/ai_extraction_methodology.md` are unchanged.

## Tickets (img1 to img5), `python -m eval.run_eval`

| | prebuilt-layout | prebuilt-invoice |
|---|---|---|
| Valid output | 5/5 | 5/5 |
| Unique fields correct | 33/33 | 12/33 |
| Per-line fields correct (as first reported) | 36/36 | 12/36 |
| Tickets needing review | 3/5 (img3, img4, img5) | 5/5 |
| Silent errors (wrong and not flagged) | 0 | 0 |
| False alarms (correct but flagged) | 3 | 4 |
| Real line items read / in ground truth | 6/6 | 0/6 |
| Placeholder rows | 0 | 5 |

- **33, not 36:** img3 has two lines, and its PO number, ticket number and date were counted on both.
- **"All correct" is not "no work":** 3 of 5 tickets still had a flagged field a person had to check.
- **"Lines 5/6" vs "no line items":** both were about prebuilt-invoice. It returned no items; the
  parser adds one empty row per ticket to hold the header, and the report counted those 5 rows.

## Inspector logs (IDL-001 to IDL-005), `python -m eval.run_log_eval`

| Fields correct | Logs fully correct | Silent errors | Caught errors | False alarms | Extra rows |
|---|---|---|---|---|---|
| 152/152 | 5/5 | 0 | 0 | 0 | 0 |

## CF tickets (CF-01 to CF-10)

There is no field-level ground truth for these, so **no accuracy figure is given**. Two consistency
checks passed:

- The parsed values match `handoff/tickets_extracted.csv` on 10/10 tickets.
- Submitted in order through the app, the rules engine flag and route match the answer key in
  `tests/test_rules_handoff.py` on 10/10 tickets.

## Gaps

- Small synthetic set, and the label mapping was written after seeing these layouts.
- No held-out tickets, and no run against the live service since the parser changed.

## Reproducing

    python -m eval.run_eval        # add --live to call Azure
    python -m eval.run_log_eval

Each writes a new git-ignored folder under `runs/` whose report says REPLAY or LIVE.
Section 7 of the methodology predates this change: `run_eval` now replays unless `--live` is given.
