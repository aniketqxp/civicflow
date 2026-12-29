"""Offline replay, review validation and persistence. No Azure calls, all state under tmp_path."""
import pytest

from app import server
from extraction import replay, to_rules
from extraction.review import apply_review
from extraction.schema import ExtractionResult, Field, TicketLine


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.delenv("CIVICFLOW_LIVE", raising=False)
    monkeypatch.setattr(server, "UPLOADS", tmp_path / "uploads")
    monkeypatch.setattr(server, "CACHE", tmp_path / "ui_cache")
    monkeypatch.setattr(server, "DB", tmp_path / "demo.db")

    def no_azure(*_):
        raise AssertionError("Azure was called")

    for ex in server.EXTRACTORS.values():
        monkeypatch.setattr(ex, "analyze", no_azure)
    return server.app.test_client()


def upload(client, name, **form):
    with (replay.IMAGES / name).open("rb") as fh:
        return client.post("/api/extract", data={"file": (fh, name), **form}, content_type="multipart/form-data")


def test_replay_is_the_default_and_records_provenance(client):
    data = upload(client, "img1.png").get_json()
    assert data["source"] == "replay"
    assert data["result"]["model_id"] == "prebuilt-layout"
    assert data["result"]["api_version"] == "2024-11-30"
    assert data["result"]["model_version"] is None   # the service reports none; don't invent one


def test_live_is_refused_unless_enabled(client):
    assert client.get("/api/config").get_json() == {"live_enabled": False}
    assert upload(client, "img1.png", offline="0").status_code == 403


def test_unknown_file_has_no_replay(client):
    r = client.post("/api/extract", data={"file": (__import__("io").BytesIO(b"not a sample"), "img1.png")},
                    content_type="multipart/form-data")
    assert r.status_code == 404


def test_submit_needs_confirmation_and_persists(client):
    data = upload(client, "img1.png").get_json()
    body = {"key": data["key"], "filename": "img1.png", "review": {}, "source": "replay"}
    assert client.post("/api/submit", json=body).status_code == 400
    assert client.get("/api/submissions").get_json() == []
    saved = client.post("/api/submit", json=body | {"confirmed": True}).get_json()
    assert saved["saved"] is True
    rows = client.get("/api/submissions").get_json()
    assert [r["submission_id"] for r in rows] == [ln["submission_id"] for ln in saved["lines"]]
    again = upload(client, "img1.png").get_json()    # "reload": the earlier save is still shown
    assert [h["submission_id"] for h in again["history"]] == [ln["submission_id"] for ln in saved["lines"]]


def line(n, **over):
    values = {"po_number": "PO-5001", "source_ticket_id": "DT-801", "date": "2026-11-12",
              "item": "PVC pipe 150 mm", "quantity": "20", "unit": "m"} | over
    return TicketLine(n, **{k: Field(raw=v, value=v, confidence=0.99, needs_review=False) for k, v in values.items()})


@pytest.mark.parametrize("field, bad", [
    ("quantity", "60abc"), ("quantity", "-5"), ("quantity", "0"), ("quantity", "20 m"), ("quantity", 60),
    ("unit", "bags"), ("po_number", "hello"), ("source_ticket_id", "DT 5; DROP"), ("item", "   "),
    ("item", "x" * 201), ("date", "31/02/2026"),
])
def test_bad_edits_are_rejected(field, bad):
    key = f"h-{field}" if field in ("po_number", "source_ticket_id", "date") else f"l0-{field}"
    with pytest.raises(ValueError):
        apply_review(ExtractionResult("x.png", "test", None, [line(1)]), {key: {"action": "edited", "value": bad}})


def test_unusable_value_cannot_be_confirmed():
    r = ExtractionResult("x.png", "test", None, [line(1)])
    r.lines[0].quantity = Field(raw="??", value=None, review_reasons=["could not normalize"])
    with pytest.raises(ValueError):
        apply_review(r, {"l0-quantity": {"action": "confirmed"}})


def test_header_audit_keeps_the_ai_value_on_every_line():
    first, second = line(1), line(2)
    second.po_number = first.po_number            # the parser shares header fields between lines
    r = ExtractionResult("x.png", "test", None, [first, second])
    records = apply_review(r, {"h-po_number": {"action": "edited", "value": "PO-5002"}})
    po = [(x["ai_value"], x["final_value"]) for x in records if x["field_name"] == "po_number"]
    assert po == [("PO-5001", "PO-5002")] * 2


def test_failure_on_line_two_saves_nothing(tmp_path, monkeypatch):
    conn = to_rules.connect(tmp_path / "t.db")
    real = to_rules.engine.submit_ticket

    def fail_on_second(c, ticket, *a):
        if ticket["line_no"] == 2:
            raise RuntimeError("boom")
        return real(c, ticket, *a)

    monkeypatch.setattr(to_rules.engine, "submit_ticket", fail_on_second)
    with pytest.raises(RuntimeError):
        to_rules.submit(conn, ExtractionResult("x.png", "test", None, [line(1), line(2)]), review={})
    conn.close()
    conn = to_rules.connect(tmp_path / "t.db")
    for table in ("submissions", "tickets", "field_reviews"):
        assert conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0, table
    conn.close()
