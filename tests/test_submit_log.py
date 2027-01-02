"""Sending a reviewed inspector log, and resetting the demo. No Azure calls, all state under tmp_path."""
import csv

from app import server
from extraction import replay
from tests.test_replay import client, upload  # noqa: F401  (client is a fixture)

LOG = "IDL-001_2026-11-05.png"


def send(client, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(server, "SENT_LOGS", tmp_path / "logs.csv")
    data = upload(client, LOG, doc="log").get_json()
    log = server.EXTRACTORS["log"].parse(replay.load(replay.find(data["key"], "log")), LOG)
    flagged = [f"m{i}-{n}" for i, row in enumerate(log.materials) for n, f in row.items() if f.needs_review]
    flagged += [f"c{i}-{n}" for i, row in enumerate(log.resources) for n, f in row.items() if f.needs_review]
    flagged += [f"h-{n}" for n in ("report_no", "log_date", "project_no", "inspector") if getattr(log, n).needs_review]
    review = {k: {"action": "confirmed"} for k in flagged}
    return client.post("/api/submit-log", json={"key": data["key"], "filename": LOG, "review": review,
                                                "confirmed": True, "source": data["source"]})


def test_log_rows_are_saved_then_cleared_by_reset(client, monkeypatch, tmp_path):  # noqa: F811
    r = send(client, monkeypatch, tmp_path)
    assert r.status_code == 200, r.get_json()
    with server.SENT_LOGS.open(newline="", encoding="utf-8") as fh:
        assert len(list(csv.DictReader(fh))) == r.get_json()["count"] > 0
    done = client.post("/api/reset-db").get_json()
    assert done["inspector_log_rows"] == r.get_json()["count"]
    assert not server.SENT_LOGS.exists()


def test_unknown_log_is_refused(client):  # noqa: F811
    assert client.post("/api/submit-log", json={"key": "0" * 16, "filename": LOG, "confirmed": True}).status_code == 404


def test_samples_are_the_current_set(client):  # noqa: F811
    names = client.get("/api/samples").get_json()
    assert names and all(n.startswith("CF-") for n in names)
