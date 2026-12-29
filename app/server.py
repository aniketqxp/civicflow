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

import json
import os
import sys
import time
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from extraction.adi import AdiLayoutExtractor  # noqa: E402
from extraction.base import threshold  # noqa: E402
from extraction.logs import AdiLogExtractor  # noqa: E402
from extraction import replay, to_rules  # noqa: E402

STATE = Path(os.getenv("CIVICFLOW_STATE_DIR") or ROOT / "runs").resolve()
UPLOADS = STATE / "uploads"
CACHE = STATE / "ui_cache"       # responses from live calls only; replay never reads it
DB = STATE / "civicflow_demo.db"
SNAPSHOT = ROOT / "rules_engine" / "civicflow" / "review_page.html"
ALLOWED = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".pdf"}

app = Flask(__name__, static_folder=str(Path(__file__).parent / "static"), static_url_path="/static")
app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024
extractor = AdiLayoutExtractor()
EXTRACTORS = {"ticket": extractor, "log": AdiLogExtractor()}


def is_log(name: str) -> bool:
    return Path(name).name.upper().startswith("IDL-")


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
                          if p.suffix.lower() in ALLOWED and is_log(p.name) == (doc == "log")
                          and (live_enabled() or replay.fixture_for(p.name, doc))))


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
    key = replay.key_for(data)
    UPLOADS.mkdir(parents=True, exist_ok=True)
    stored = UPLOADS / f"{key}{ext}"
    stored.write_bytes(data)
    doc = "log" if request.form.get("doc") == "log" else "ticket"
    ex = EXTRACTORS[doc]
    live = request.form.get("offline") == "0"
    if live and not live_enabled():
        return jsonify(error="live Azure calls are off; start the server with CIVICFLOW_LIVE=1"), 403

    raw, source, note, raw_path, t0 = None, "replay", None, None, time.perf_counter()
    if live:
        try:
            raw = ex.analyze(stored)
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
    body = request.get_json(silent=True)
    if not isinstance(body, dict):
        return jsonify(error="bad request"), 400
    key, name = str(body.get("key", "")), Path(str(body.get("filename", ""))).name
    review = body.get("review", {})
    if not isinstance(review, dict) or not all(isinstance(v, dict) for v in review.values()):
        return jsonify(error="bad review payload"), 400
    if body.get("confirmed") is not True:
        return jsonify(error="confirm that you checked the values before sending"), 400
    if not key.isalnum():
        return jsonify(error="analyze this ticket first"), 404
    # use the same response the person was shown: a live one, or the saved sample
    path = cache_file(key, "ticket") if body.get("source") == "live" else replay.find(key, "ticket")
    if path is None or not path.exists():
        return jsonify(error="analyze this ticket first"), 404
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
    """Start the demo database over (POs and invoices reloaded from the test pack)."""
    DB.unlink(missing_ok=True)
    to_rules.connect(DB).close()
    return jsonify(ok=True)


if __name__ == "__main__":
    print(f"live Azure calls: {'ENABLED' if live_enabled() else 'off (replaying saved samples)'}")
    app.run(host="127.0.0.1", port=5000, debug=False)
