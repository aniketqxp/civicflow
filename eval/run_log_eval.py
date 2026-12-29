"""Score inspector log extraction against the one log source file (ground_truth_logs/inspector_logs.xlsx).

    python -m eval.run_log_eval                       # replay saved responses (fixtures/azure/logs), no API calls
    python -m eval.run_log_eval --live                # call Azure once per log, saving to runs/logs_raw

Same measures as the ticket eval: accuracy, silent errors (wrong and not flagged - the
dangerous kind), caught errors (wrong but flagged), false alarms (right but flagged).
A row the extractor missed entirely counts every one of its fields as a silent error.
Scored: the header fields, Contractor Resources, and Materials Received (the rule 7 table).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.log_truth import TRUTH_XLSX, load_logs  # noqa: E402
from extraction import normalize  # noqa: E402
from extraction.logs import LOG_HEADER_FIELDS, MATERIAL_FIELDS, RESOURCE_FIELDS, AdiLogExtractor  # noqa: E402

TEXT = {"supplier", "material", "name", "inspector", "remarks"}
NUMBER = {"qty", "count"}


def same(name, pred, truth) -> bool:
    if truth in ("", None):
        return pred in ("", None)               # a blank cell must stay blank
    if pred is None:
        return False
    if name in NUMBER:
        return isinstance(pred, (int, float)) and abs(float(pred) - float(truth)) < 1e-9
    if name in TEXT:
        return " ".join(str(pred).lower().split()) == " ".join(str(truth).lower().split())
    if name == "unit":
        return str(pred) == str(normalize.unit(str(truth))[0])
    if name == "ticket_nos":
        split = lambda s: [p.strip().upper() for p in str(s).split(",") if p.strip()]
        return split(pred) == split(truth)
    return str(pred) == str(truth)


def pair_rows(gt_rows, pred_rows, key):
    """Pair by the row's key text (ticket nos. / trade), falling back to position."""
    left, pairs = list(pred_rows), []
    for i, g in enumerate(gt_rows):
        hit = next((p for p in left if same(key, p[key].value, g[key])), None)
        if hit is None and i < len(pred_rows) and pred_rows[i] in left:
            hit = pred_rows[i]
        if hit is not None:
            left.remove(hit)
        pairs.append((g, hit))
    return pairs, len(left)


def score_log(gt: dict, log) -> dict:
    out = {"log": gt["report_no"], "fields": [], "extra_rows": 0, "warnings": log.warnings}

    def add(section, row, name, f, truth):
        out["fields"].append({"section": section, "row": row, "field": name, "truth": truth,
                              "raw": f.raw if f else None, "pred": f.value if f else None,
                              "conf": f.confidence if f else None,
                              "flagged": bool(f.needs_review) if f else False,   # a missed row is not flagged
                              "reasons": f.review_reasons if f else ["row not found"],
                              "correct": f is not None and same(name, f.value, truth)})

    for n in LOG_HEADER_FIELDS:
        add("header", 0, n, getattr(log, n), gt[n])
    for section, fields, key in (("materials", MATERIAL_FIELDS, "ticket_nos"), ("resources", RESOURCE_FIELDS, "name")):
        pairs, extra = pair_rows(gt[section], getattr(log, section), key)
        out["extra_rows"] += extra
        for i, (g, p) in enumerate(pairs, start=1):
            for n in fields:
                add(section, i, n, p[n] if p else None, g[n])
    return out


def summarize(scored):
    fs = [f for s in scored for f in s["fields"]]
    wrong = [f for f in fs if not f["correct"]]
    return {"logs": len(scored), "fields_total": len(fs), "fields_correct": len(fs) - len(wrong),
            "accuracy": round((len(fs) - len(wrong)) / len(fs), 4) if fs else None,
            "logs_all_correct": sum(all(f["correct"] for f in s["fields"]) for s in scored),
            "silent_errors": sum(not f["flagged"] for f in wrong),
            "caught_errors": sum(f["flagged"] for f in wrong),
            "false_alarms": sum(f["flagged"] for f in fs if f["correct"]),
            "extra_rows": sum(s["extra_rows"] for s in scored)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--truth", type=Path, default=TRUTH_XLSX, help="the log source workbook")
    ap.add_argument("--raw", type=Path, help="saved Azure responses (default depends on --live)")
    ap.add_argument("--live", action="store_true", help="call Azure for each log first (uses free-tier pages)")
    ap.add_argument("--delay", type=float, default=3.5)
    args = ap.parse_args()

    ex, scored = AdiLogExtractor(), []
    args.raw = (args.raw or ROOT / ("runs/logs_raw" if args.live else "fixtures/azure/logs")).resolve()
    args.raw.mkdir(parents=True, exist_ok=True)
    for gt in load_logs(args.truth):
        img = ROOT / gt["image"]
        raw_path = args.raw / f"{img.stem}.raw.json"
        if args.live:
            raw_path.write_text(json.dumps(ex.analyze(img), indent=1), encoding="utf-8")
            time.sleep(args.delay)
        if not raw_path.exists():
            sys.exit(f"no saved response for {img.name} in {args.raw}; see fixtures/azure/README.md")
        log = ex.parse(json.loads(raw_path.read_text(encoding="utf-8")), gt["image"])
        scored.append(score_log(gt, log))

    s = summarize(scored)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = ROOT / "runs" / f"{stamp}_logs_{'live' if args.live else 'replay'}"
    mode = "LIVE: new Azure calls" if args.live else "REPLAY of saved responses: the current parser, no new Azure calls"
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "scores.json").write_text(json.dumps({"summary": s, "logs": scored}, indent=1, default=str),
                                         encoding="utf-8")
    md = [f"# Inspector log eval - {stamp}", "", f"**{mode}**", "",
          f"{s['logs']} synthetic logs, {s['fields_total']} fields. Truth: `{args.truth.relative_to(ROOT)}`. "
          f"Responses: `{args.raw.relative_to(ROOT)}`.", "",
          "| Fields correct | Accuracy | Logs 100% | Silent errors | Caught errors | False alarms | Extra rows |",
          "|---|---|---|---|---|---|---|",
          f"| {s['fields_correct']}/{s['fields_total']} | {s['accuracy']:.1%} | {s['logs_all_correct']}/{s['logs']} | "
          f"{s['silent_errors']} | {s['caught_errors']} | {s['false_alarms']} | {s['extra_rows']} |", ""]
    issues = [(sc["log"], f) for sc in scored for f in sc["fields"] if not f["correct"] or f["flagged"]]
    if issues:
        md += ["| Log | Section | Row | Field | Truth | Read | Value | Conf | Flagged | OK |", "|---|" * 1 + "---|" * 9]
        for lg, f in issues:
            md.append(f"| {lg} | {f['section']} | {f['row']} | {f['field']} | {f['truth']} | {f['raw']} | {f['pred']} | "
                      f"{f['conf'] if f['conf'] is None else round(f['conf'], 2)} | "
                      f"{'yes: ' + '; '.join(f['reasons']) if f['flagged'] else 'no'} | {'Y' if f['correct'] else 'N'} |")
    (run_dir / "report.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"logs: {s['fields_correct']}/{s['fields_total']} fields ({s['accuracy']:.1%}), "
          f"logs 100% {s['logs_all_correct']}/{s['logs']}, silent errors {s['silent_errors']}, "
          f"caught {s['caught_errors']}, false alarms {s['false_alarms']}, extra rows {s['extra_rows']}")
    print(f"report: {run_dir / 'report.md'}")


if __name__ == "__main__":
    main()
