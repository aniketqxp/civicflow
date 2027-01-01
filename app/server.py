"""Local demo UI for CivicFlow AI extraction.

    .venv/Scripts/python.exe -m app.server      ->  http://127.0.0.1:5000

Each upload is sent to Azure Document Intelligence (prebuilt-layout) and the parsed fields
come back with confidence and on-page location. Two document types, picked at the top of the UI:
  - delivery tickets  -> extraction.adi.AdiLayoutExtractor, can be sent to the rules engine
  - inspector logs    -> extraction.logs.AdiLogExtractor, extraction only here; rows go to the engine via eval/export_logs_csv.py. Raw responses are cached by file hash, so:
  - 'offline mode' in the UI replays saved results (no free-tier pages)
  - if Azure is unreachable during a demo, a saved result is used (and labelled as such)
"""
from __future__ import annotations

import hashlib
import csv
import json
import sys
import time
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from extraction.adi import AdiLayoutExtractor  # noqa: E402
from extraction.base import threshold  # noqa: E402
from extraction.logs import AdiLogExtractor, INSPECTOR_LOG_COLUMNS, to_inspector_rows  # noqa: E402
from extraction import to_rules  # noqa: E402

UPLOADS = ROOT / "runs" / "uploads"
CACHE = ROOT / "runs" / "ui_cache"
ALLOWED = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".pdf"}

app = Flask(__name__, static_folder=str(Path(__file__).parent / "static"), static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
extractor = AdiLayoutExtractor()
EXTRACTORS = {"ticket": extractor, "log": AdiLogExtractor()}


def is_log(name: str) -> bool:
    return Path(name).name.upper().startswith("IDL-")


def is_current_sample(name: str) -> bool:
    """The current demo set is the 10 CF tickets and 5 IDL inspector logs."""
    upper = Path(name).name.upper()
    return upper.startswith("CF-") or upper.startswith("IDL-")


def cache_file(key: str, doc: str) -> Path:
    """Logs are cached apart from tickets: the log call also asks Azure for key-value pairs."""
    return CACHE / (f"{key}.log.raw.json" if doc == "log" else f"{key}.raw.json")


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def seed_cache_from_eval_runs() -> int:
    """Make responses saved by eval runs reusable here (keyed by image hash)."""
    CACHE.mkdir(parents=True, exist_ok=True)
    n = 0
    saved = [(p, "ticket") for p in sorted((ROOT / "runs").glob("*/adi-layout/*.raw.json"))] +             [(p, "log") for p in sorted((ROOT / "runs" / "logs_raw").glob("*.raw.json"))]
    for raw_path, doc in saved:
        img = ROOT / "imgs" / f"{raw_path.name.split('.')[0]}.png"
        if img.exists():
            target = cache_file(sha(img.read_bytes()), doc)
            if not target.exists():
                target.write_bytes(raw_path.read_bytes())
                n += 1
    return n


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/pm-review")
def pm_review():
    """Open the standalone PM review prototype from the local demo server."""
    return send_from_directory(ROOT / "rules_engine" / "civicflow", "review_page.html")


@app.get("/api/samples")
def samples():
    """Sample files for one document type: ?doc=ticket (default) or ?doc=log."""
    want_log = request.args.get("doc") == "log"
    return jsonify(sorted(p.name for p in (ROOT / "imgs").iterdir()
                          if p.suffix.lower() in ALLOWED and is_current_sample(p.name)
                          and is_log(p.name) == want_log))


@app.get("/samples/<path:name>")
def sample_file(name):
    return send_from_directory(ROOT / "imgs", name)


@app.get("/uploads/<path:name>")
def uploads(name):
    return send_from_directory(UPLOADS, name)


@app.post("/api/extract")
def api_extract():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="no file"), 400
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED:
        return jsonify(error=f"unsupported file type {ext}"), 400
    data = f.read()
    key = sha(data)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    stored = UPLOADS / f"{key}{ext}"
    stored.write_bytes(data)
    doc = "log" if request.form.get("doc") == "log" else "ticket"
    ex = EXTRACTORS[doc]
    cache_path = cache_file(key, doc)
    offline = request.form.get("offline") == "1"

    source, note, t0 = "azure", None, time.perf_counter()
    if offline:
        if not cache_path.exists():
            return jsonify(error="offline mode: no saved result for this file"), 404
        raw, source = json.loads(cache_path.read_text(encoding="utf-8")), "saved"
    else:
        try:
            raw = ex.analyze(stored)
            CACHE.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(raw), encoding="utf-8")
        except Exception as e:  # network / quota problems during a demo
            if not cache_path.exists():
                return jsonify(error=f"Azure call failed: {type(e).__name__}: {e}"), 502
            raw, source, note = json.loads(cache_path.read_text(encoding="utf-8")), "saved", f"Azure unavailable ({type(e).__name__})"
    elapsed = time.perf_counter() - t0

    result = ex.parse(raw, f.filename)
    if doc == "ticket":
        result.raw_response_path = str(cache_path.relative_to(ROOT))
    pages = [{"width": p.get("width"), "height": p.get("height"), "unit": p.get("unit")} for p in raw.get("pages", [])]
    return jsonify(result=result.to_dict(), doc=doc, pages=pages, image_url=f"/uploads/{stored.name}", key=key,
                   is_pdf=ext == ".pdf", source=source, note=note, seconds=round(elapsed, 1),
                   threshold=threshold())


@app.post("/api/submit")
def api_submit():
    """A person checked the fields and pressed Submit: send each line to the rules engine.

    Values come from the saved extraction for this file (by hash), not from the browser.
    The browser only sends the person's review: which flagged fields they confirmed, and
    any values they corrected (re-checked and normalized here).
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="request body must be valid JSON"), 400
    key, name = str(body.get("key", "")), str(body.get("filename", ""))
    review = body.get("review") or {}
    if not isinstance(review, dict) or not all(isinstance(v, dict) for v in review.values()):
        return jsonify(error="bad review payload"), 400
    cache_path = CACHE / f"{key}.raw.json"
    if not key.isalnum() or not cache_path.exists():
        return jsonify(error="analyze this ticket first"), 404
    result = extractor.parse(json.loads(cache_path.read_text(encoding="utf-8")), name)
    conn = to_rules.connect()
    try:
        return jsonify(lines=to_rules.submit(conn, result, source_file=name, review=review),
                       db=str(to_rules.DEMO_DB.relative_to(ROOT)))
    except ValueError as e:
        return jsonify(error=str(e)), 422
    finally:
        conn.close()


@app.post("/api/submit-log")
def api_submit_log():
    """Append a reviewed inspector log to the engine handoff CSV.

    The current rules engine accepts inspector logs through its CSV loader; it does
    not expose a live log submission API. Keep the same reviewed, validated handoff
    format used by eval.export_logs_csv.
    """
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="request body must be valid JSON"), 400
    key, name = str(body.get("key", "")), str(body.get("filename", ""))
    review = body.get("review") or {}
    cache_path = CACHE / f"{key}.log.raw.json"
    if not key.isalnum() or not cache_path.exists():
        return jsonify(error="analyze this inspector log first"), 404
    if not isinstance(review, dict) or not all(isinstance(v, dict) for v in review.values()):
        return jsonify(error="bad review payload"), 400
    log = EXTRACTORS["log"].parse(json.loads(cache_path.read_text(encoding="utf-8")), name)
    if log.warnings:
        return jsonify(error="; ".join(log.warnings)), 422
    fields = {f"h-{n}": getattr(log, n) for n in ("report_no", "log_date", "project_no", "inspector")}
    fields.update({f"m{i}-{n}": f for i, row in enumerate(log.materials) for n, f in row.items()})
    fields.update({f"c{i}-{n}": f for i, row in enumerate(log.resources) for n, f in row.items()})
    unknown = sorted(set(review) - set(fields))
    if unknown:
        return jsonify(error=f"unknown review fields: {', '.join(unknown)}"), 400
    unresolved = sorted(k for k, f in fields.items() if f.needs_review and k not in review)
    if unresolved:
        return jsonify(error=f"{len(unresolved)} flagged field(s) not yet confirmed or corrected: {', '.join(unresolved)}"), 422
    for k, action in review.items():
        f = fields[k]
        if action.get("action") == "edited":
            from extraction.logs import NORMALIZERS
            value, problem = NORMALIZERS[f.name](str(action.get("value", "")))
            if value is None or problem:
                return jsonify(error=f"{f.name}: {problem or 'empty value'}"), 422
            f.value = value
        elif action.get("action") == "confirmed":
            if f.value is None and f.raw is None:
                return jsonify(error=f"{k}: there is no value to confirm; edit it instead"), 422
        else:
            return jsonify(error=f"{k}: action must be 'confirmed' or 'edited'"), 400
    rows = to_inspector_rows(log)
    if not rows:
        return jsonify(error="no materials received rows to send"), 422
    out_path = ROOT / "handoff" / "inspector_logs_extracted.csv"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    exists = out_path.exists() and out_path.stat().st_size > 0
    with out_path.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=INSPECTOR_LOG_COLUMNS)
        if not exists:
            writer.writeheader()
        writer.writerows(rows)
    return jsonify(rows=rows, count=len(rows), file=str(out_path.relative_to(ROOT)), destination="engine CSV handoff")


@app.get("/api/submissions")
def api_submissions():
    conn = to_rules.connect()
    try:
        rows = conn.execute("SELECT * FROM submissions ORDER BY submission_id DESC LIMIT 50").fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.post("/api/reset-db")
def api_reset_db():
    """Clear demo submissions and inspector log handoff rows; keep reference data."""
    conn = to_rules.connect()
    try:
        ticket_submissions = conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
    finally:
        conn.close()
    to_rules.DEMO_DB.unlink(missing_ok=True)
    conn = to_rules.connect()
    conn.close()
    log_path = ROOT / "handoff" / "inspector_logs_extracted.csv"
    log_rows = 0
    if log_path.exists():
        import csv
        with log_path.open(newline="", encoding="utf-8") as fh:
            log_rows = max(0, sum(1 for _ in csv.DictReader(fh)))
        log_path.unlink()
    return jsonify(ok=True, ticket_submissions=ticket_submissions, inspector_log_rows=log_rows)


if __name__ == "__main__":
    print(f"seeded {seed_cache_from_eval_runs()} saved results from eval runs")
    app.run(host="127.0.0.1", port=5000, debug=False)
