import csv
import io
import json

from fastapi.testclient import TestClient
from sqlalchemy import event

from app import db
import app.main as main


def test_real_upload_list_missing_conflicts_and_immutable_exports():
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer)
    writer.writerow(["Tanglishlyrics", "Tamillyrics", "Mood", "Movie"])
    original = [["[]", "[]", "sad", ""], ["['', '  ']", "[]", "happy", "B"],
                ["['vanakkam', 'hello']", "['தமிழ்']", "happy", "C"],
                ["['vanakkam', 'hello']", "['தமிழ்']", "sad", "D"]]
    writer.writerows(original)
    with TestClient(main.app) as client:
        preview = client.post("/datasets/columns", files={"file": ("lyrics.csv", buffer.getvalue())})
        assert preview.status_code == 200
        assert list(main.STORE.iterdir()) == []
        made = client.post("/datasets", params={"text": "Tanglishlyrics", "label": "Mood"},
                           files={"file": ("lyrics.csv", buffer.getvalue())})
        assert made.status_code == 202
        base = "/datasets/" + made.json()["id"]
        status = client.get(base + "/status")
        assert status.status_code == 200
        assert status.json()["status"] == "done"
        assert status.json()["progress"]["stage"] == "Analysis complete"
        assert status.headers["cache-control"] == "no-store"
        analysis = client.get(base + "/analysis").json()
        health = client.get(base + "/health").json()
        assert analysis["exact_duplicates"] == [[3, 4]]
        assert health["missing_cells"] == 5
        assert health["label_conflicts"]["rows"] == 2
        assert health["missing_text_records"] == 2
        assert health["possible_leakage"] is None
        issues = client.get(base + "/files/issues_report.csv")
        versions = []
        for key in ["first", "second"]:
            applied = client.post(base + "/decisions", files={"file": ("decisions.csv", issues.content)},
                                  headers={"Idempotency-Key": key})
            assert applied.status_code == 200, applied.text
            export_id = applied.json()["export_id"]
            downloaded = client.get(base + f"/exports/{export_id}/cleaned_dataset.csv")
            assert downloaded.status_code == 200
            assert list(csv.reader(io.StringIO(downloaded.text)))[1:] == original
            audit = client.get(base + f"/exports/{export_id}/audit_log.json")
            assert audit.status_code == 200
            versions.append((export_id, downloaded.content, audit.content))
        assert versions[0][0] != versions[1][0]
        for export_id, csv_content, audit_content in versions:
            assert client.get(base + f"/exports/{export_id}/cleaned_dataset.csv").content == csv_content
            assert client.get(base + f"/exports/{export_id}/audit_log.json").content == audit_content


def test_status_reads_only_progress_and_legacy_status_still_works():
    id = "c" * 32
    db.add(id=id, status="done", settings={}, report={"analysis": {"large": "x" * 1_000_000}})
    queries = []
    def capture(conn, cursor, statement, parameters, context, executemany):
        queries.append(statement)
    event.listen(db.engine, "before_cursor_execute", capture)
    try:
        with TestClient(main.app) as client:
            response = client.get(f"/datasets/{id}/status")
        assert response.json() == {"status": "done", "error": None, "progress": None}
        assert len(response.content) < 100
        assert any("JSON_EXTRACT" in sql for sql in queries)
        assert not any("datasets.settings" in sql for sql in queries)
    finally:
        event.remove(db.engine, "before_cursor_execute", capture)
