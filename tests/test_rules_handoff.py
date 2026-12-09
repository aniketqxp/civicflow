"""Extraction -> rules engine hand-off, checked against Arpit's Sprint 5 answer key.

The test-pack ticket images aren't made yet, so each case is built as an ExtractionResult
with the values the image would show. Then it goes through to_rules.submit(), the same
path the server uses.
"""
from pathlib import Path

from extraction import to_rules
from extraction.schema import ExtractionResult, Field, TicketLine

CASES = [  # case, ticket, PO, material, qty as printed, unit, date as printed, expected (flag, route)
    ("CF-01", "DT-501", "PO-5001", "PVC pipe 150 mm", "60", "m", "2026-11-04", ("None", "PM review")),
    ("CF-02", "DT-502", "PO-5002", "Steel anchor bolt", "90", "ea", "2026-11-05", ("None", "PM review")),
    ("CF-03", "DT-503", "PO-5003", "Ductile iron pipe 200 mm", "90", "m", "2026-11-06", ("Over-invoiced", "Hold")),
    ("CF-04", "DT-504", "PO-5004", "HDPE conduit 50 mm", "40", "m", "2026-11-09", ("Wrong unit", "Hold")),
    ("CF-05", "DT-505", "PO-5005", "Granular base", "12.5", "t", "2026-11-09", ("None", "PM review")),
    ("CF-06", "DT-501", "PO-5001", "PVC pipe 150 mm", "60", "m", "2026-11-04", ("Duplicate ticket", "Block repeat")),
    ("CF-07", "DT-506", "PO-5006", "Gate valve 150 mm", "8", "ea", "2026-11-10", ("Wrong material", "Hold")),
    ("CF-08", "DT-507", "PO-5007", "PVC pipe 150 mm", "60", "m", "2026-11-04", ("None", "PM review")),
    ("CF-09", "DT-508", "PO-5008", "PVC pipe 150 mm", "30", "m", "2026-11-10", ("Wrong PO", "Hold")),
    ("CF-10", "DT-509", "PO-5009", "Concrete spacer", "1,200", "ea", "11 Nov 2026", ("None", "PM review")),
]


def fake_result(tid, po, mat, qty, unit, ddate, img):
    f = lambda v: Field(raw=v, value=None, confidence=0.99, needs_review=False)  # raw only: engine cleans it
    line = TicketLine(1, po_number=f(po), source_ticket_id=f(tid), date=f(ddate),
                      item=f(mat), quantity=f(qty), unit=f(unit))
    return ExtractionResult(source_file=img, service="test", model_version=None, lines=[line])


def test_answer_key_through_handoff(tmp_path: Path):
    conn = to_rules.connect(tmp_path / "t.db")
    for case, tid, po, mat, qty, unit, ddate, expected in CASES:
        [res] = to_rules.submit(conn, fake_result(tid, po, mat, qty, unit, ddate, f"{case}.png"))
        assert (res["flag"], res["route"]) == expected, case
    assert conn.execute("SELECT quantity FROM tickets WHERE ticket_id='DT-501'").fetchone()[0] == 60
    assert conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0] == 10


def test_missing_field_sends_nothing(tmp_path: Path):
    conn = to_rules.connect(tmp_path / "t.db")
    r = fake_result("DT-501", "PO-5001", "PVC pipe 150 mm", "60", "m", "2026-11-04", "x.png")
    r.lines[0].quantity = Field.missing()
    try:
        to_rules.submit(conn, r)
        raise AssertionError("expected ValueError")
    except ValueError as e:
        assert "quantity" in str(e)
    assert conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0] == 0


def _line(n, tid, po, mat, qty, unit, ddate="2026-11-12"):
    f = lambda v: Field(raw=v, value=None, confidence=0.99, needs_review=False)
    return TicketLine(n, po_number=f(po), source_ticket_id=f(tid), date=f(ddate),
                      item=f(mat), quantity=f(qty), unit=f(unit))


def _invoice(conn, inv, line_no, tid, po, mat, qty, unit):
    conn.execute("INSERT INTO invoices (invoice_id, line_no, invoice_date, ticket_ref, po_ref, material, "
                 "qty_billed, unit) VALUES (?,?,?,?,?,?,?,?)", (inv, line_no, "2026-11-12", tid, po, mat, qty, unit))


def test_two_line_ticket_checks_both_lines(tmp_path: Path):
    """Engine v02: line 2 of the same ticket is checked, not blocked as a duplicate."""
    conn = to_rules.connect(tmp_path / "t.db")
    _invoice(conn, "INV-9001", 1, "DT-701", "PO-5001", "PVC pipe 150 mm", 20, "m")
    _invoice(conn, "INV-9001", 2, "DT-701", "PO-5001", "Steel anchor bolt", 30, "ea")
    r = ExtractionResult("DT-701.png", "test", None, [
        _line(1, "DT-701", "PO-5001", "PVC pipe 150 mm", "20", "m"),
        _line(2, "DT-701", "PO-5001", "Steel anchor bolt", "30", "pcs")])
    assert [(x["flag"], x["route"]) for x in to_rules.submit(conn, r)] == [("None", "PM review")] * 2
    assert [x["flag"] for x in to_rules.submit(conn, r)] == ["Duplicate ticket"] * 2


def test_resubmit_after_invoice_arrives(tmp_path: Path):
    conn = to_rules.connect(tmp_path / "t.db")
    r = ExtractionResult("DT-702.png", "test", None, [_line(1, "DT-702", "PO-5005", "Granular base", "12.5", "tonne")])
    assert to_rules.submit(conn, r)[0]["flag"] == "Awaiting invoice"
    _invoice(conn, "INV-9002", 1, "DT-702", "PO-5005", "Granular base", 12.5, "t")
    assert to_rules.submit(conn, r)[0]["route"] == "PM review"


# ---------- a person's review before the rules check (extraction/review.py) ----------

def _flag(field):
    field.needs_review, field.confidence = True, 0.42
    return field


def test_unresolved_flag_sends_nothing(tmp_path: Path):
    conn = to_rules.connect(tmp_path / "t.db")
    r = fake_result("DT-501", "PO-5001", "PVC pipe 150 mm", "60", "m", "2026-11-04", "x.png")
    _flag(r.lines[0].quantity)
    try:
        to_rules.submit(conn, r, review={})
        raise AssertionError("expected ValueError")
    except ValueError as e:
        assert "l0-quantity" in str(e)
    assert conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0] == 0


def test_corrected_value_reaches_engine_and_is_logged(tmp_path: Path):
    """AI misread 60 as 90 (CF-01 invoice says 60): the person's correction is what gets checked."""
    conn = to_rules.connect(tmp_path / "t.db")
    r = fake_result("DT-501", "PO-5001", "PVC pipe 150 mm", "90", "m", "2026-11-04", "x.png")
    _flag(r.lines[0].quantity)
    [res] = to_rules.submit(conn, r, review={"l0-quantity": {"action": "edited", "value": "60"}})
    assert (res["flag"], res["route"]) == ("None", "PM review")
    assert res["edited_fields"] == ["quantity"]
    row = conn.execute("SELECT ai_raw, ai_confidence, action, final_value FROM field_reviews "
                       "WHERE submission_id=? AND field_name='quantity'", (res["submission_id"],)).fetchone()
    assert tuple(row) == ("90", 0.42, "edited", "60")
    assert conn.execute("SELECT COUNT(*) FROM field_reviews").fetchone()[0] == 6   # every field, flagged or not


def test_confirmed_value_is_sent_as_read(tmp_path: Path):
    conn = to_rules.connect(tmp_path / "t.db")
    r = fake_result("DT-503", "PO-5003", "Ductile iron pipe 200 mm", "90", "m", "2026-11-06", "x.png")
    _flag(r.lines[0].quantity)
    [res] = to_rules.submit(conn, r, review={"l0-quantity": {"action": "confirmed"}})
    assert res["flag"] == "Over-invoiced"      # CF-03 answer: confirming doesn't change what the rules see


def test_header_edit_applies_to_every_line(tmp_path: Path):
    conn = to_rules.connect(tmp_path / "t.db")
    _invoice(conn, "INV-9003", 1, "DT-703", "PO-5001", "PVC pipe 150 mm", 20, "m")
    _invoice(conn, "INV-9003", 2, "DT-703", "PO-5001", "Steel anchor bolt", 30, "ea")
    r = ExtractionResult("DT-703.png", "test", None, [
        _line(1, "DT-7O3", "PO-5001", "PVC pipe 150 mm", "20", "m"),        # letter O misread
        _line(2, "DT-7O3", "PO-5001", "Steel anchor bolt", "30", "ea")])
    out = to_rules.submit(conn, r, review={"h-source_ticket_id": {"action": "edited", "value": "DT-703"}})
    assert [(x["ticket_id"], x["route"]) for x in out] == [("DT-703", "PM review")] * 2


def test_unreadable_edit_is_rejected(tmp_path: Path):
    conn = to_rules.connect(tmp_path / "t.db")
    r = fake_result("DT-501", "PO-5001", "PVC pipe 150 mm", "60", "m", "2026-11-04", "x.png")
    for bad in ({"l0-quantity": {"action": "edited", "value": "sixty"}},
                {"h-date": {"action": "edited", "value": "04/11/2026"}},
                {"l3-quantity": {"action": "confirmed"}},
                {"l0-unit": {"action": "approve"}}):
        try:
            to_rules.submit(conn, r, review=bad)
            raise AssertionError(f"accepted {bad}")
        except ValueError:
            pass
    assert conn.execute("SELECT COUNT(*) FROM submissions").fetchone()[0] == 0
