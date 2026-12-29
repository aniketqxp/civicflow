"""Recompute every figure on the demo page from the saved synthetic responses, offline.

    python civicflow-demo/evidence.py      (exit 1 if the page disagrees)
"""
import contextlib
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TMP = Path(tempfile.mkdtemp(prefix="civicflow-evidence-"))
os.environ["CIVICFLOW_LIVE"] = "0"
os.environ["CIVICFLOW_STATE_DIR"] = str(TMP / "state")
sys.path[:0] = [str(ROOT), str(ROOT / "tests")]

from app.server import app  # noqa: E402
from eval import run_eval, run_log_eval  # noqa: E402
from eval.log_truth import load_logs  # noqa: E402
from extraction.logs import AdiLogExtractor  # noqa: E402
from test_rules_handoff import CASES  # noqa: E402

client = app.test_client()
got = {"tickets": str(len(client.get("/api/samples").get_json())),
       "logs": str(len(client.get("/api/samples?doc=log").get_json()))}

# tickets img1-img5: the ordinary eval, written to a temp folder
with contextlib.redirect_stdout(io.StringIO()):
    run_eval.main(["--out", str(TMP / "eval")])
s = json.loads((TMP / "eval" / "scores.json").read_text(encoding="utf-8"))["summaries"]
for key, name in (("layout_unique", "adi-layout"), ("invoice_unique", "adi-invoice")):
    got[key] = f"{s[name]['unique_correct']}/{s[name]['unique_total']}"
got["review"] = f"{s['adi-layout']['tickets_needing_review']}/{s['adi-layout']['tickets']}"

# inspector logs
ex, scored = AdiLogExtractor(), []
for gt in load_logs():
    raw = ROOT / "fixtures" / "azure" / "logs" / f"{Path(gt['image']).stem}.raw.json"
    scored.append(run_log_eval.score_log(gt, ex.parse(json.loads(raw.read_text(encoding="utf-8")), gt["image"])))
logs = run_log_eval.summarize(scored)
got["log_fields"] = f"{logs['fields_correct']}/{logs['fields_total']}"

# CF routing: each image through the app's own extract and submit endpoints, in order
match = 0
for case, *_, expected in CASES:
    [img] = (ROOT / "imgs").glob(f"{case}_*.png")
    with img.open("rb") as fh:
        x = client.post("/api/extract", data={"file": (fh, img.name), "offline": "1"}).get_json()
    r = client.post("/api/submit", json={"key": x["key"], "filename": img.name, "source": x["source"],
                                         "review": {}, "confirmed": True}).get_json()
    match += [(ln["flag"], ln["route"]) for ln in r.get("lines", [])] == [expected]
got["routing"] = f"{match}/{len(CASES)}"

page = dict(re.findall(r'data-ev="(\w+)">([^<]+)<', (HERE / "index.html").read_text(encoding="utf-8")))
for key in sorted(got.keys() | page.keys()):
    print(f"{'ok  ' if got.get(key) == page.get(key) else 'FAIL'} {key:15} computed {got.get(key)}  page {page.get(key)}")
sys.exit(0 if got == page else 1)
