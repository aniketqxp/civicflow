"""Server integrity tests: refused uploads, review validation, and log confirmation.

Uses invented bytes, synthetic ADI payloads, temp state under tmp_path, and Flask's test client.
No Azure calls, no network, no real sample files or existing uploads/DB touched.
"""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path

import pytest

from app import server
from extraction import replay
from extraction.review import apply_review, normalize_edit
from extraction.schema import ExtractionResult
from tests.test_offline import Doc
from tests.test_replay import line as ticket_line

MAT_HEAD = ["Time", "Entry type", "Ticket No.", "Supplier", "Material", "PO line", "Qty", "Unit", "Inspected?", "Remarks"]


def _synthetic_ticket_raw() -> dict:
    d = Doc()
    t1 = d.table([["Ticket Number:", "DT-9901"], ["PO Number:", "PO-5001"], ["Delivery Date:", "2026-11-12"]])
    t2 = d.table([["Item", "Quantity", "Unit"], ["PVC pipe 150 mm", "20", "m"]])
    return d.raw([t1, t2])


def _synthetic_log_raw(qty: str = "40", qty_conf: float = 0.50) -> dict:
    d = Doc()
    t_mat = d.table([
        MAT_HEAD,
        ["08:20", "Per delivery", "DT-9901", "Synthetic Supply", "PVC pipe 150 mm",
         "PO-5001", qty, "m", "Yes", "ok"],
    ], conf={qty: qty_conf})
    t_res = d.table([
        ["Type", "Trade / equipment", "Count", "Status"],
        ["Labour", "Crew A", "2", "Working"],
    ])
    kvs = [
        {"key": {"content": k}, "value": {"content": v, "boundingRegions": []}, "confidence": 0.99}
        for k, v in (
            ("Report No.:", "IDL-901"),
            ("Date:", "2026-11-12"),
            ("Project no.:", "PRJ-01"),
            ("Inspector:", "Test Inspector"),
        )
    ]
    return d.raw([t_mat, t_res], kvs)


@pytest.fixture
def isolated_client(tmp_path: Path, monkeypatch):
    monkeypatch.delenv("CIVICFLOW_LIVE", raising=False)
    monkeypatch.setattr(server, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(server, "CACHE", tmp_path / "ui_cache")
    monkeypatch.setattr(server, "DB", tmp_path / "demo.db")
    monkeypatch.setattr(server, "SENT_LOGS", tmp_path / "sent_logs.csv")

    def no_azure(*_):
        raise AssertionError("Azure should not be called")

    for ex in server.EXTRACTORS.values():
        monkeypatch.setattr(ex, "analyze", no_azure)
    return server.app.test_client()


def _post_file(client, payload: bytes, filename: str = "synthetic.png", **form):
    return client.post(
        "/api/extract",
        data={"file": (io.BytesIO(payload), filename), **form},
        content_type="multipart/form-data",
    )


def _files_in(folder: Path) -> list[Path]:
    return list(folder.iterdir()) if folder.exists() else []


# --- /api/extract upload storage integrity ---

def test_extract_refused_offline_unknown_does_not_store_upload(isolated_client):
    r = _post_file(isolated_client, b"invented-unknown-offline-bytes", "synthetic.png")
    assert r.status_code == 404
    assert _files_in(server.UPLOADS) == []


def test_extract_refused_live_disabled_does_not_store_upload(isolated_client):
    r = _post_file(isolated_client, b"invented-live-disabled-bytes", "synthetic.png", offline="0")
    assert r.status_code == 403
    assert _files_in(server.UPLOADS) == []


@pytest.mark.parametrize("payload, filename, form", [
    (b"invented-bytes", "notes.txt", {}),
    (b"", "empty.png", {}),
    (b"invented-bytes", "synthetic.png", {"doc": "unknown_type"}),
])
def test_extract_bad_requests_do_not_store_upload(isolated_client, payload, filename, form):
    r = _post_file(isolated_client, payload, filename, **form)
    assert r.status_code == 400
    assert _files_in(server.UPLOADS) == []


def test_extract_live_opt_in_failure_without_replay_stores_nothing(isolated_client, monkeypatch):
    monkeypatch.setenv("CIVICFLOW_LIVE", "1")

    def boom(_path):
        raise RuntimeError("simulated outage")

    monkeypatch.setattr(server.EXTRACTORS["ticket"], "analyze", boom)
    r = _post_file(isolated_client, b"invented-live-fail-bytes", "synthetic.png", offline="0")
    assert r.status_code == 404
    assert _files_in(server.UPLOADS) == []
    assert _files_in(server.CACHE) == []


def test_extract_live_opt_in_success_persists_upload_and_cache(isolated_client, monkeypatch):
    monkeypatch.setenv("CIVICFLOW_LIVE", "1")
    payload = b"invented-live-ok-bytes"
    seen_bytes = []

    def fake_analyze(path: Path):
        seen_bytes.append(path.read_bytes())
        return _synthetic_ticket_raw()

    monkeypatch.setattr(server.EXTRACTORS["ticket"], "analyze", fake_analyze)
    r = _post_file(isolated_client, payload, "synthetic.png", offline="0")
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["source"] == "live"
    assert seen_bytes == [payload]
    assert len(_files_in(server.UPLOADS)) == 1
    assert len(_files_in(server.CACHE)) == 1
    served = isolated_client.get(body["image_url"])
    assert served.status_code == 200
    assert served.data == payload


def test_extract_known_synthetic_replay_persists_upload(isolated_client, tmp_path: Path, monkeypatch):
    payload = b"invented-replay-ticket-bytes"
    key = replay.key_for(payload)
    fixture = tmp_path / "synthetic.raw.json"
    fixture.write_text(json.dumps(_synthetic_ticket_raw()), encoding="utf-8")
    monkeypatch.setattr(replay, "find", lambda k, doc: fixture if (k == key and doc == "ticket") else None)

    r = _post_file(isolated_client, payload, "synthetic.png")
    assert r.status_code == 200, r.get_json()
    body = r.get_json()
    assert body["source"] == "replay"
    assert body["key"] == key
    assert len(_files_in(server.UPLOADS)) == 1


# --- falsy & malformed review payloads ---

@pytest.mark.parametrize("bad_review", [[], "", 0, False, None, "bad", 123, {"h-po_number": "not-a-dict"}])
@pytest.mark.parametrize("endpoint", ["/api/submit", "/api/submit-log"])
def test_submit_endpoints_reject_malformed_review_types(isolated_client, endpoint, bad_review):
    r = isolated_client.post(endpoint, json={
        "key": "a" * 16,
        "filename": "synthetic.png",
        "review": bad_review,
        "confirmed": True,
        "source": "replay",
    })
    assert r.status_code == 400
    assert "bad review payload" in r.get_json()["error"]
    assert not server.DB.exists()
    assert not server.SENT_LOGS.exists()


@pytest.mark.parametrize("bad_review", [[], "", 0, False])
def test_apply_review_rejects_falsy_non_dict(bad_review):
    res = ExtractionResult("synthetic.png", "test", None, [ticket_line(1)])
    with pytest.raises(ValueError, match="bad review payload"):
        apply_review(res, bad_review)


# --- /api/submit-log confirmation and field review validation ---

def _setup_synthetic_log(tmp_path: Path, monkeypatch, raw_dict: dict) -> str:
    payload = b"invented-synthetic-log-bytes"
    key = replay.key_for(payload)
    fixture = tmp_path / "synthetic_log.raw.json"
    fixture.write_text(json.dumps(raw_dict), encoding="utf-8")
    monkeypatch.setattr(replay, "find", lambda k, doc: fixture if (k == key and doc == "log") else None)
    return key


@pytest.mark.parametrize("confirmed_field", [{}, {"confirmed": False}, {"confirmed": "true"}, {"confirmed": 1}, {"confirmed": None}])
def test_submit_log_requires_explicit_confirmation(isolated_client, tmp_path: Path, monkeypatch, confirmed_field):
    key = _setup_synthetic_log(tmp_path, monkeypatch, _synthetic_log_raw())
    body = {"key": key, "filename": "synthetic_log.png", "review": {"m0-qty": {"action": "confirmed"}},
            "source": "replay", **confirmed_field}
    r = isolated_client.post("/api/submit-log", json=body)
    assert r.status_code == 400
    assert "confirm" in r.get_json()["error"]
    assert not server.SENT_LOGS.exists()


def test_submit_log_edit_field_normalizes_and_persists(isolated_client, tmp_path: Path, monkeypatch):
    key = _setup_synthetic_log(tmp_path, monkeypatch, _synthetic_log_raw(qty="40", qty_conf=0.50))
    r = isolated_client.post("/api/submit-log", json={
        "key": key,
        "filename": "synthetic_log.png",
        "review": {
            "m0-qty": {"action": "edited", "value": "45.5"},
            "h-report_no": {"action": "edited", "value": "idl-902"},
        },
        "confirmed": True,
        "source": "replay",
    })
    assert r.status_code == 200, r.get_json()
    with server.SENT_LOGS.open(newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) == 1
    assert rows[0]["qty"] == "45.5"
    assert rows[0]["report_no"] == "IDL-902"


@pytest.mark.parametrize("review, expected_status", [
    ({"m0-qty": {"action": "edited", "value": 45}}, 422),
    ({"m0-qty": {"action": "edited", "value": "   "}}, 422),
    ({"m0-qty": {"action": "edited", "value": "20 m"}}, 422),
    ({"m0-qty": {"action": "edited", "value": "-5"}}, 422),
    ({"m0-qty": {"action": "edited", "value": "0"}}, 422),
    ({"m0-qty": {"action": "confirmed"}, "h-report_no": {"action": "edited", "value": "hello"}}, 422),
    ({"m0-qty": {"action": "confirmed", "extra": 1}}, 400),
])
def test_submit_log_rejects_invalid_review_edits(isolated_client, tmp_path: Path, monkeypatch, review, expected_status):
    key = _setup_synthetic_log(tmp_path, monkeypatch, _synthetic_log_raw(qty="40", qty_conf=0.50))
    r = isolated_client.post("/api/submit-log", json={
        "key": key,
        "filename": "synthetic_log.png",
        "review": review,
        "confirmed": True,
        "source": "replay",
    })
    assert r.status_code == expected_status
    assert not server.SENT_LOGS.exists()


def test_submit_log_rejects_confirming_unusable_value(isolated_client, tmp_path: Path, monkeypatch):
    key = _setup_synthetic_log(tmp_path, monkeypatch, _synthetic_log_raw(qty="??", qty_conf=0.50))
    r = isolated_client.post("/api/submit-log", json={
        "key": key,
        "filename": "synthetic_log.png",
        "review": {"m0-qty": {"action": "confirmed"}},
        "confirmed": True,
        "source": "replay",
    })
    assert r.status_code == 422
    assert not server.SENT_LOGS.exists()


@pytest.mark.parametrize("endpoint", ["/api/submit", "/api/submit-log"])
def test_submit_endpoints_reject_bad_source_and_filename(isolated_client, endpoint):
    r1 = isolated_client.post(endpoint, json={
        "key": "a" * 16, "filename": "synthetic.png", "review": {}, "confirmed": True, "source": "other",
    })
    assert r1.status_code == 400
    r2 = isolated_client.post(endpoint, json={
        "key": "a" * 16, "filename": 123, "review": {}, "confirmed": True, "source": "replay",
    })
    assert r2.status_code == 400


@pytest.mark.parametrize("problem, expected_msg", [
    ("not a valid value", "material: not a valid value"),
    (None, "material: empty value"),
])
def test_submit_log_none_normalizer_error_does_not_echo_raw_text(
    isolated_client, tmp_path: Path, monkeypatch, problem, expected_msg
):
    raw_secret = "SENSITIVE-USER-INPUT-999"
    key = _setup_synthetic_log(tmp_path, monkeypatch, _synthetic_log_raw(qty="40", qty_conf=0.50))
    monkeypatch.setitem(server.NORMALIZERS, "material", lambda _text: (None, problem))

    with pytest.raises(ValueError, match=f"^{expected_msg}$"):
        normalize_edit("material", raw_secret, normalizers=server.NORMALIZERS, echo_unreadable=False)

    r = isolated_client.post("/api/submit-log", json={
        "key": key,
        "filename": "synthetic_log.png",
        "review": {
            "m0-qty": {"action": "confirmed"},
            "m0-material": {"action": "edited", "value": raw_secret},
        },
        "confirmed": True,
        "source": "replay",
    })
    assert r.status_code == 422
    assert r.get_json()["error"] == expected_msg
    assert raw_secret not in r.get_json()["error"]
    assert not server.SENT_LOGS.exists()
