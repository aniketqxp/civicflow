# CivicFlow

Sheridan WIL prototype (Fall 2026). Delivery tickets are read by AI, checked by rules, and approved by people.
All data is synthetic.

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
copy .env.example .env            # add AZURE_DI_ENDPOINT and AZURE_DI_KEY. Never commit .env
.venv\Scripts\python -m app.server   # http://127.0.0.1:5000
```
Without Azure keys, turn on "Use saved results" in the UI to replay the sample tickets.

## Tests
```
.venv\Scripts\python -m pytest tests                          # extraction + hand-off
cd rules_engine\civicflow && ..\..\.venv\Scripts\python run_tests.py   # rules engine vs answer key
```
