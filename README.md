# CivicFlow

Sheridan WIL prototype (Fall 2026). Delivery tickets are read by AI, checked by rules, and approved by people.
All data is synthetic. The live browser-only demo is at https://civicflow.aniketshinde.dev.

| Folder | What | Owner |
|---|---|---|
| `extraction/` | Azure Document Intelligence extraction, normalization, hand-off to the rules engine (`to_rules.py`) | Aniket |
| `app/` | Local extraction demo UI (Flask) | Aniket |
| `eval/`, `ground_truth/`, `runs/20261112T213257Z/` | Extraction accuracy eval and the Sprint 5 results | Aniket |
| `rules_engine/civicflow/` | SQLite database and rules engine (v02) | Vasudev |
| `docs/` | Methodology and results write-up | |

## Run it
```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m app.server   # http://127.0.0.1:5000
```
**Offline is the default.** No `.env` or Azure key is needed: the app replays saved Azure responses for
the synthetic sample images (img1 to img5, CF-01 to CF-10, IDL-001 to IDL-005) and refuses anything
else. See `fixtures/azure/README.md`.

For live calls, copy `.env.example` to `.env` (never commit it), start with `CIVICFLOW_LIVE=1` set, and
switch off "Use saved results". `CIVICFLOW_STATE_DIR` moves uploads and the demo database elsewhere.

The "PM review page" link shows `rules_engine/civicflow/review_page.html`. It is a **static snapshot**:
it does not receive tickets submitted in this app.

Eval figures: see `docs/eval_recount_2026-12-29.md`.

## Tests
```
.venv\Scripts\python -m pytest tests                          # extraction + hand-off
cd rules_engine\civicflow && ..\..\.venv\Scripts\python run_tests.py   # rules engine vs answer key
```
