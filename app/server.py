"""Local demo UI for CivicFlow AI extraction.

    .venv/Scripts/python.exe -m app.server      ->  http://127.0.0.1:5000

Offline by default: the sample images are answered from saved Azure responses
(extraction/replay.py) and nothing is sent anywhere. Live Azure calls need CIVICFLOW_LIVE=1
in the environment AND "Use saved results" switched off in the UI.

Two document types, picked at the top of the UI:
  - delivery tickets  -> extraction.adi.AdiLayoutExtractor, can be sent to the rules engine
  - inspector logs    -> extraction.logs.AdiLogExtractor, extraction only here; rows go to the
                         engine via eval/export_logs_csv.py

Uploads, live responses and the demo database go under runs/, or CIVICFLOW_STATE_DIR.
"""
from __future__ import annotations

import csv
import json
import os
import sys
import tempfile
import time
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from extraction.adi import AdiLayoutExtractor  # noqa: E402
from extraction.base import threshold  # noqa: E402
from extraction.logs import (AdiLogExtractor, INSPECTOR_LOG_COLUMNS, NORMALIZERS,  # noqa: E402
                             to_inspector_rows)
from extraction.review import MAX_TEXT, _QUANTITY, _REFERENCE  # noqa: E402
from extraction import replay, to_rules  # noqa: E402

STATE = Path(os.getenv("CIVICFLOW_STATE_DIR") or ROOT / "runs").resolve()
UPLOADS = STATE / "uploads"
CACHE = STATE / "ui_cache"       # responses from live calls only; replay never reads it
DB = STATE / "civicflow_demo.db"
SENT_LOGS = STATE / "inspector_logs_sent.csv"   # same columns as handoff/inspector_logs_extracted.csv
SNAPSHOT = ROOT / "rules_engine" / "civicflow" / "review_page.html"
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
    """Logs are cached apart from tickets."""
    return CACHE / (f"{key}.log.raw.json" if doc == "log" else f"{key}.raw.json")


def live_enabled() -> bool:
    return os.getenv("CIVICFLOW_LIVE") == "1"


def history(ticket_id) -> list[dict]:
    """What has already been saved for this ticket number (survives a page reload)."""
    if not ticket_id or not DB.exists():
        return []
    conn = to_rules.connect(DB)
    try:
        rows = conn.execute("SELECT submission_id, line_no, flag, route, created_at FROM submissions "
                            "WHERE ticket_id = ? ORDER BY submission_id", (str(ticket_id),)).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


@app.get("/api/config")
def api_config():
    return jsonify(live_enabled=live_enabled())


@app.get("/pm-review")
def pm_review():
    """Vasudev's PM review page, shown as built, with a label saying what it is."""
    banner = ('<div role="note" style="background:#fff4ce;color:#323130;padding:10px 16px;text-align:center;'
              'font:600 14px sans-serif">Static snapshot of the rules engine\'s PM review page (synthetic '
              'CF-01 to CF-10). Not connected to this app: tickets you submit here do not appear, and '
              'decisions stay in this browser only.</div>')
    html = SNAPSHOT.read_text(encoding="utf-8")
    return html.replace("<body>", "<body>" + banner, 1)


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/samples")
def samples():
    """Sample files for one document type: ?doc=ticket (default) or ?doc=log.
    Offline, only samples that have a saved result are offered."""
    doc = "log" if request.args.get("doc") == "log" else "ticket"
    return jsonify(sorted(p.name for p in (ROOT / "imgs").iterdir()
                          if p.suffix.lower() in ALLOWED and is_current_sample(p.name)
                          and is_log(p.name) == (doc == "log")
                          and (live_enabled() or replay.fixture_for(p.name, doc))))


@app.get("/samples/<path:name>")
def sample_file(name):
    return send_from_directory(ROOT / "imgs", name)


@app.get("/uploads/<path:name>")
def uploads(name):
    return send_from_directory(UPLOADS, name)


def _parse_submit_request(body, doc: str):
    """Validate common request envelope and resolve the saved extraction path."""
    if not isinstance(body, dict):
        return None, (jsonify(error="request body must be valid JSON"), 400)
    if "review" in body:
        review = body["review"]
        if not isinstance(review, dict) or not all(isinstance(k, str) and isinstance(v, dict) for k, v in review.items()):
            return None, (jsonify(error="bad review payload"), 400)
    else:
        review = {}
    if body.get("confirmed") is not True:
        return None, (jsonify(error="confirm that you checked the values before sending"), 400)
    source = body.get("source")
    if source is not None and source not in ("replay", "live"):
        return None, (jsonify(error="bad source"), 400)
    filename = body.get("filename", "")
    if not isinstance(filename, str):
        return None, (jsonify(error="bad filename"), 400)
    name = Path(filename).name
    label = "inspector log" if doc == "log" else "ticket"
    key = body.get("key")
    if not isinstance(key, str) or not key.isalnum():
        return None, (jsonify(error=f"analyze this {label} first"), 404)
    # use the same response the person was shown: a live one, or the saved sample
    path = cache_file(key, doc) if source == "live" else replay.find(key, doc)
    if path is None or not path.exists():
        return None, (jsonify(error=f"analyze this {label} first"), 404)
    return (key, name, review, path), None


@app.post("/api/extract")
def api_extract():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="no file"), 400
    ext = Path(f.filename).suffix.lower()
    if ext not in ALLOWED:
        return jsonify(error=f"unsupported file type {ext}"), 400
    raw_doc = request.form.get("doc")
    if raw_doc in (None, "", "ticket"):
        doc = "ticket"
    elif raw_doc == "log":
        doc = "log"
    else:
        return jsonify(error=f"unsupported document type {raw_doc}"), 400
    live = request.form.get("offline") == "0"
    if live and not live_enabled():
        return jsonify(error="live Azure calls are off; start the server with CIVICFLOW_LIVE=1"), 403
    data = f.read()
    if not data:
        return jsonify(error="empty file"), 400
    key = replay.key_for(data)
    ex = EXTRACTORS[doc]

    raw, source, note, raw_path, t0 = None, "replay", None, None, time.perf_counter()
    if live:
        try:
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_path = Path(tmp_dir) / f"{key}{ext}"
                tmp_path.write_bytes(data)
                raw = ex.analyze(tmp_path)
            CACHE.mkdir(parents=True, exist_ok=True)
            raw_path = cache_file(key, doc)
            raw_path.write_text(json.dumps(raw), encoding="utf-8")
            source = "live"
        except Exception as e:  # network / quota problems during a demo
            note = f"Azure unavailable ({type(e).__name__})"
    if raw is None:
        raw_path = replay.find(key, doc)
        if raw_path is None:
            return jsonify(error=note or "offline: no saved result for this file (samples only)"), 404
        raw = replay.load(raw_path)
    elapsed = time.perf_counter() - t0

    result = ex.parse(raw, f.filename)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    stored = UPLOADS / f"{key}{ext}"
    stored.write_bytes(data)
    past = []
    if doc == "ticket":
        result.raw_response_path = str(raw_path.relative_to(ROOT) if raw_path.is_relative_to(ROOT) else raw_path)
        past = history(result.lines[0].source_ticket_id.value) if result.lines else []
    pages = [{"width": p.get("width"), "height": p.get("height"), "unit": p.get("unit")} for p in raw.get("pages", [])]
    return jsonify(result=result.to_dict(), doc=doc, pages=pages, image_url=f"/uploads/{stored.name}", key=key,
                   is_pdf=ext == ".pdf", source=source, note=note, seconds=round(elapsed, 1),
                   history=past, threshold=threshold())


@app.post("/api/submit")
def api_submit():
    """A person checked the fields and pressed Submit: send each line to the rules engine.

    Values come from the saved extraction for this file (by hash), not from the browser.
    The browser only sends the person's review: which flagged fields they confirmed, and
    any values they corrected (re-checked and normalized here), plus "confirmed": true,
    the person's statement that they checked the ticket.
    """
    parsed, err = _parse_submit_request(request.get_json(silent=True), "ticket")
    if err is not None:
        return err
    _, name, review, path = parsed
    result = extractor.parse(json.loads(path.read_text(encoding="utf-8")), name)
    conn = to_rules.connect(DB)
    try:
        lines = to_rules.submit(conn, result, source_file=name, review=review)
    except ValueError as e:
        return jsonify(error=str(e)), 422
    finally:
        conn.close()
    # read back on a new connection: only report "saved" for rows that are really on disk
    conn = to_rules.connect(DB)
    try:
        ids = [ln["submission_id"] for ln in lines]
        marks = ",".join("?" * len(ids))
        found = conn.execute(f"SELECT COUNT(*) FROM submissions WHERE submission_id IN ({marks})", ids).fetchone()[0]
    finally:
        conn.close()
    if found != len(ids):
        return jsonify(error="the submission was not found in the database after saving"), 500
    return jsonify(lines=lines, saved=True, db=DB.name)


@app.post("/api/submit-log")
def api_submit_log():
    """Append a reviewed inspector log to a CSV the rules engine can load.

    The current rules engine accepts inspector logs through its CSV loader; it does
    not expose a live log submission API. Keep the same reviewed, validated handoff
    format used by eval.export_logs_csv.
    """
    parsed, err = _parse_submit_request(request.get_json(silent=True), "log")
    if err is not None:
        return err
    _, name, review, path = parsed
    log = EXTRACTORS["log"].parse(json.loads(path.read_text(encoding="utf-8")), name)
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
        field_name = k.split("-", 1)[1]
        act = action.get("action")
        if act not in ("confirmed", "edited"):
            return jsonify(error=f"{k}: action must be 'confirmed' or 'edited'"), 400
        if set(action) - ({"action", "value"} if act == "edited" else {"action"}):
            return jsonify(error=f"{k}: unexpected data in review entry"), 400
        if act == "edited":
            raw_val = action.get("value")
            if not isinstance(raw_val, str) or not raw_val.strip():
                return jsonify(error=f"{field_name}: a corrected value must be non-empty text"), 422
            text = raw_val.strip()
            if len(text) > MAX_TEXT:
                return jsonify(error=f"{field_name}: longer than {MAX_TEXT} characters"), 422
            if field_name in ("qty", "count") and not _QUANTITY.fullmatch(text):
                return jsonify(error=f"{field_name}: '{text}' must be a plain positive number, without a unit"), 422
            value, problem = NORMALIZERS[field_name](text)
            if value is None or problem:
                return jsonify(error=f"{field_name}: {problem or 'empty value'}"), 422
            if field_name in ("qty", "count") and value <= 0:
                return jsonify(error=f"{field_name}: must be greater than zero"), 422
            if field_name in ("report_no", "project_no", "po_line") and not _REFERENCE.fullmatch(value):
                return jsonify(error=f"{field_name}: '{text}' is not a reference number"), 422
            if field_name == "ticket_nos" and not all(_REFERENCE.fullmatch(p) for p in value.split(", ")):
                return jsonify(error=f"{field_name}: '{text}' is not a valid ticket number list"), 422
            f.value = value
        else:
            if f.value is None and (f.raw is None or "could not normalize" in f.review_reasons):
                return jsonify(error=f"{k}: there is no usable value to confirm; edit it instead"), 422
    rows = to_inspector_rows(log)
    if not rows:
        return jsonify(error="no materials received rows to send"), 422
    SENT_LOGS.parent.mkdir(parents=True, exist_ok=True)
    is_new = not SENT_LOGS.exists() or SENT_LOGS.stat().st_size == 0
    with SENT_LOGS.open("a", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=INSPECTOR_LOG_COLUMNS)
        if is_new:
            writer.writeheader()
        writer.writerows(rows)
    return jsonify(rows=rows, count=len(rows), file=SENT_LOGS.name, destination="engine CSV handoff")


@app.get("/api/submissions")
def api_submissions():
    conn = to_rules.connect(DB)
    try:
        rows = conn.execute("SELECT * FROM submissions ORDER BY submission_id DESC LIMIT 50").fetchall()
        return jsonify([dict(r) for r in rows])
    finally:
        conn.close()


@app.post("/api/reset-db")
def api_reset_db():
    """Clear demo submissions and the sent inspector log rows; POs and invoices are loaded again."""
    conn = to_rules.connect(DB)
    try:
        ticket_submissions = conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0]
    finally:
        conn.close()
    DB.unlink(missing_ok=True)
    to_rules.connect(DB).close()
    log_rows = 0
    if SENT_LOGS.exists():
        with SENT_LOGS.open(newline="", encoding="utf-8") as fh:
            log_rows = sum(1 for _ in csv.DictReader(fh))
        SENT_LOGS.unlink()
    return jsonify(ok=True, ticket_submissions=ticket_submissions, inspector_log_rows=log_rows)


if __name__ == "__main__":
    print(f"live Azure calls: {'ENABLED' if live_enabled() else 'off (replaying saved samples)'}")
    app.run(host="127.0.0.1", port=5000, debug=False)
