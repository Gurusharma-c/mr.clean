"""Real HTTP/ASGI regressions; conftest isolates the SQLite database and storage."""
import io
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import func, select

from app import db
import app.main as main


def test_non_zip_xlsx_inspection_and_failed_job_have_controlled_responses():
    before = set(Path(tempfile.gettempdir()).glob("mrclean-columns-*"))
    with db.engine.connect() as connection:
        count = connection.execute(select(func.count()).select_from(db.datasets)).scalar_one()
    # Default raise_server_exceptions=True makes any unhandled exception fail this test.
    with TestClient(main.app) as client:
        preview = client.post("/datasets/columns", files={"file": ("bad.xlsx", b"not a zip archive")})
        assert preview.status_code == 400, preview.text
        assert "Invalid XLSX archive" in preview.json()["detail"]
        assert set(Path(tempfile.gettempdir()).glob("mrclean-columns-*")) == before
        assert list(main.STORE.iterdir()) == []
        with db.engine.connect() as connection:
            assert connection.execute(select(func.count()).select_from(db.datasets)).scalar_one() == count
        made = client.post("/datasets", files={"file": ("bad.xlsx", b"not a zip archive")})
        assert made.status_code == 202, made.text
        assert made.json()["status"] == "queued"
        base = "/datasets/" + made.json()["id"]
        status = client.get(base + "/status")
        assert status.status_code == 200
        assert status.json()["status"] == "failed"
        assert "Invalid XLSX archive" in status.json()["error"]
        path = main.STORE / made.json()["id"]
        # Accepted failed jobs retain their original upload, as with other bad formats.
        assert {item.name for item in path.iterdir()} == {"original.xlsx"}
        assert (path / "original.xlsx").read_bytes() == b"not a zip archive"
        assert client.get(base + "/analysis").status_code == 409
        assert client.get(base + "/files/cleaned_dataset.csv").status_code == 404


def test_valid_xlsx_still_inspects_and_analyzes():
    workbook = Workbook()
    workbook.active.append(["body", "target"])
    workbook.active.append(["Enaku romba pidikum", "pos"])
    stream = io.BytesIO()
    workbook.save(stream)
    workbook.close()
    data = stream.getvalue()
    with TestClient(main.app) as client:
        preview = client.post("/datasets/columns", files={"file": ("valid.xlsx", data)})
        assert preview.status_code == 200, preview.text
        assert preview.json() == {"columns": ["body", "target"]}
        assert list(main.STORE.iterdir()) == []
        made = client.post("/datasets", files={"file": ("valid.xlsx", data)},
                           params={"text": "body", "label": "target"})
        assert made.status_code == 202, made.text
        base = "/datasets/" + made.json()["id"]
        assert client.get(base + "/status").json()["status"] == "done"
        original = client.get(base + "/files/original_dataset.csv")
        assert original.status_code == 200
        assert "Enaku romba pidikum,pos" in original.text
        assert (main.STORE / made.json()["id"] / "original.xlsx").read_bytes() == data
