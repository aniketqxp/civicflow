"""Score extractors against ground_truth/*.json.

    python -m eval.run_eval                                  # call Azure, both extractors
    python -m eval.run_eval --extractors adi-layout
    python -m eval.run_eval --cached runs/20261112T2000Z     # re-parse saved responses, no Azure calls

Metrics (per extractor):
  valid output rate  - result passes schema.validate() for every ticket
  field accuracy     - fields correct / total ground-truth fields (6 fields x every GT line)
  silent errors      - wrong fields NOT flagged needs_review (the number that matters for safety)
  false alarms       - correct fields flagged needs_review (the cost in user effort)
"""
from __future__ import annotations

import argparse
import difflib
import json
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from extraction.adi import EXTRACTORS  # noqa: E402
from extraction import normalize  # noqa: E402
from extraction.schema import ALL_FIELDS, validate  # noqa: E402


def load_truth(gt_dir: Path) -> list[dict]:
    return [json.loads(p.read_text(encoding="utf-8")) | {"stem": p.stem} for p in sorted(gt_dir.glob("*.json"))]


def same(name: str, pred, truth) -> bool:
    if pred is None:
        return False
    if name == "quantity":
        return isinstance(pred, (int, float)) and abs(float(pred) - float(truth)) < 1e-9
    if name == "item":
        return " ".join(str(pred).lower().split()) == " ".join(str(truth).lower().split())
    if name == "unit":   # truth may be written "tonnes"/"pcs"; compare the standard codes
        return str(pred) == str(normalize.unit(str(truth))[0])
    return str(pred) == str(truth)


def match_lines(gt_lines: list[dict], pred_lines: list[dict]) -> list[tuple[dict, dict | None]]:
    """Greedy pairing by item-text similarity, so line order on the ticket does not matter."""
    left, pairs = list(pred_lines), []
    for g in gt_lines:
        best = max(left, default=None, key=lambda p: difflib.SequenceMatcher(
            None, str(g["item"]).lower(), str(p["item"]["value"] or "").lower()).ratio())
        if best is not None:
            left.remove(best)
        pairs.append((g, best))
    return pairs


def score_ticket(gt: dict, result: dict | None, error: str | None) -> dict:
    problems = [error] if error else validate(result)
    out = {"ticket": gt["stem"], "case": gt.get("case"), "valid": not problems, "problems": problems,
           "gt_lines": len(gt["lines"]), "pred_lines": len((result or {}).get("lines") or []), "fields": []}
    pred_lines = (result or {}).get("lines") or []
    for li, (g, p) in enumerate(match_lines(gt["lines"], pred_lines) if result else [(g, None) for g in gt["lines"]]):
        for name in ALL_FIELDS:
            f = (p or {}).get(name) or {}
            out["fields"].append({
                "line": li + 1, "field": name, "truth": g[name], "raw": f.get("raw"), "pred": f.get("value"),
                "confidence": f.get("confidence"), "flagged": bool(f.get("needs_review", True)),
                "reasons": f.get("review_reasons", []), "source": f.get("source"),
                "correct": same(name, f.get("value"), g[name]),
            })
    return out


def summarize(tickets: list[dict]) -> dict:
    fields = [f for t in tickets for f in t["fields"]]
    n = len(fields)
    correct = sum(f["correct"] for f in fields)
    by_field = defaultdict(lambda: [0, 0])
    for f in fields:
        by_field[f["field"]][0] += f["correct"]
        by_field[f["field"]][1] += 1
    wrong = [f for f in fields if not f["correct"]]
    right = [f for f in fields if f["correct"]]
    conf = lambda fs: round(sum(f["confidence"] for f in fs if f["confidence"] is not None) /  # noqa: E731
                            max(1, sum(f["confidence"] is not None for f in fs)), 3) if fs else None
    return {
        "tickets": len(tickets),
        "valid_output": sum(t["valid"] for t in tickets),
        "fields_total": n, "fields_correct": correct, "field_accuracy": round(correct / n, 4) if n else None,
        "tickets_all_correct": sum(all(f["correct"] for f in t["fields"]) for t in tickets),
        "by_field": {k: f"{c}/{t}" for k, (c, t) in by_field.items()},
        "silent_errors": sum(not f["flagged"] for f in wrong),
        "caught_errors": sum(f["flagged"] for f in wrong),
        "false_alarms": sum(f["flagged"] for f in right),
        "mean_conf_correct": conf(right), "mean_conf_wrong": conf(wrong),
        "lines_gt": sum(t["gt_lines"] for t in tickets), "lines_pred": sum(t["pred_lines"] for t in tickets),
    }


def render_report(run: dict) -> str:
    md = [f"# Extraction eval - {run['run_id']}", "",
          f"Ground truth: {run['n_tickets']} synthetic tickets, {run['summaries'][next(iter(run['summaries']))]['fields_total']} "
          f"fields (6 per line). Confidence threshold: {run['threshold']}.", ""]
    md += ["| Extractor | Valid output | Fields correct | Accuracy | Tickets 100% | Silent errors | Caught errors | False alarms | Lines (pred/GT) | Mean latency s |",
           "|---|---|---|---|---|---|---|---|---|---|"]
    for name, s in run["summaries"].items():
        md.append(f"| {name} | {s['valid_output']}/{s['tickets']} | {s['fields_correct']}/{s['fields_total']} | "
                  f"{s['field_accuracy']:.1%} | {s['tickets_all_correct']}/{s['tickets']} | {s['silent_errors']} | "
                  f"{s['caught_errors']} | {s['false_alarms']} | {s['lines_pred']}/{s['lines_gt']} | "
                  f"{run['latency'].get(name, '-')} |")
    for name, s in run["summaries"].items():
        md += ["", f"## {name}", "", "Per field: " + ", ".join(f"`{k}` {v}" for k, v in s["by_field"].items()),
               f"Mean confidence - correct: {s['mean_conf_correct']}, wrong: {s['mean_conf_wrong']}", "",
               "| Ticket | Line | Field | Truth | Raw read | Normalized | Conf | Flagged | OK |", "|---|---|---|---|---|---|---|---|---|"]
        for t in run["tickets"][name]:
            for f in t["fields"]:
                if f["correct"] and not f["flagged"]:
                    continue  # only show the interesting rows
                c = "" if f["confidence"] is None else f"{f['confidence']:.2f}"
                md.append(f"| {t['ticket']} | {f['line']} | {f['field']} | {f['truth']} | {f['raw']} | {f['pred']} | {c} | "
                          f"{'yes: ' + '; '.join(f['reasons']) if f['flagged'] else 'no'} | {'Y' if f['correct'] else '**N**'} |")
    return "\n".join(md) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--extractors", nargs="+", default=list(EXTRACTORS))
    ap.add_argument("--cached", type=Path, help="existing run dir: re-parse saved raw responses, no API calls")
    ap.add_argument("--gt", type=Path, default=ROOT / "ground_truth")
    ap.add_argument("--delay", type=float, default=3.5, help="seconds between API calls (F0 is rate limited)")
    args = ap.parse_args(argv)

    from extraction.base import threshold
    truth = load_truth(args.gt)
    run_dir = (args.cached or ROOT / "runs" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")).resolve()
    run = {"run_id": run_dir.name, "n_tickets": len(truth), "threshold": threshold(),
           "summaries": {}, "tickets": {}, "latency": {}}
    for name in args.extractors:
        ex = EXTRACTORS[name]()
        d = run_dir / name
        d.mkdir(parents=True, exist_ok=True)
        tickets, times = [], []
        for gt in truth:
            img = ROOT / gt["file"]
            raw_path = d / f"{gt['stem']}.raw.json"
            result, error = None, None
            try:
                if args.cached:
                    raw = json.loads(raw_path.read_text(encoding="utf-8"))
                else:
                    t0 = time.perf_counter()
                    raw = ex.analyze(img)
                    times.append(time.perf_counter() - t0)
                    raw_path.write_text(json.dumps(raw, indent=1), encoding="utf-8")
                    time.sleep(args.delay)
                res = ex.parse(raw, gt["file"])
                res.raw_response_path = str(raw_path.relative_to(ROOT))
                result = res.to_dict()
                (d / f"{gt['stem']}.extraction.json").write_text(json.dumps(result, indent=1), encoding="utf-8")
            except Exception as e:  # a crash counts as invalid output, keep going
                error = f"{type(e).__name__}: {e}"
                print(f"  [{name}] {gt['stem']}: {error}", file=sys.stderr)
            tickets.append(score_ticket(gt, result, error))
        run["tickets"][name] = tickets
        run["summaries"][name] = s = summarize(tickets)
        if times:
            run["latency"][name] = round(sum(times) / len(times), 2)
        print(f"{name}: valid {s['valid_output']}/{s['tickets']}, fields {s['fields_correct']}/{s['fields_total']} "
              f"({s['field_accuracy']:.1%}), silent errors {s['silent_errors']}, false alarms {s['false_alarms']}")
    (run_dir / "scores.json").write_text(json.dumps(run, indent=1, default=str), encoding="utf-8")
    (run_dir / "report.md").write_text(render_report(run), encoding="utf-8")
    print(f"report: {run_dir / 'report.md'}")


if __name__ == "__main__":
    main()
