import json
import tempfile
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.main import app
import app.main as main_module
from app import db

client = TestClient(app)


def _create_impact_dataset(client):
    data = (
        b"text,label,split\n"
        b"bright sunny day,pos,train\n"
        b"wonderful good news,pos,train\n"
        b"awful dark night,neg,train\n"
        b"terrible bad news,neg,train\n"
        b"sunny morning,pos,test\n"
        b"dark evening,neg,test\n"
    )
    made = client.post("/datasets", files={"file": ("impact.csv", data)}, params={"split": "split"})
    assert made.status_code == 202, made.text
    dataset_id = made.json()["id"]
    base = f"/datasets/{dataset_id}"
    assert client.get(base + "/status").json()["status"] == "done"
    decisions = b"row,text,action,new_label\n"
    assert client.post(base + "/decisions", files={"file": ("decisions.csv", decisions)}).status_code == 200
    return dataset_id


def _remove_dataset_record(dataset_id):
    with db.engine.begin() as connection:
        connection.execute(delete(db.datasets).where(db.datasets.c.id == dataset_id))


def test_upload_decide_download():
    data = b'[{"text":"nalla padam","label":"pos"},{"text":"nalla padam","label":"pos"}]'
    made = client.post("/datasets", files={"file": ("a.json", data)})
    assert made.status_code == 202, made.text
    base = f"/datasets/{made.json()['id']}"
    assert client.get(base + "/status").json()["status"] == "done"
    assert client.get(base + "/health").json()["total_records"] == 2
    assert client.get(base + "/files/quality_report.pdf").content[:4] == b"%PDF"
    assert client.get(base + "/analysis").json()["exact_duplicates"] == [[1, 2]]
    decisions = b"row,text,action,new_label\n2,nalla padam,remove,\n"
    assert client.post(base + "/decisions", files={"file": ("d.csv", decisions)}).status_code == 200
    assert client.post(base + "/decisions", files={"file": ("d.csv", decisions)}).status_code == 200
    cleaned = client.get(base + "/files/cleaned_dataset.csv").text
    assert cleaned.count("nalla padam") == 1
    audit = client.get(base + "/files/audit_log.json")
    assert audit.status_code == 200
    assert len(audit.json()["decisions"]) == 1
    assert audit.json()["decisions"][0]["action"] == "remove"


def test_impact_rejects_empty_cleaned_training_data():
    data = b'text,label,split\nnalla padam,pos,train\nsari padam,neg,train\nmokka padam,neg,test\n'
    made = client.post("/datasets", files={"file": ("a.csv", data)}, params={"split": "split"})
    assert made.status_code == 202
    base = f"/datasets/{made.json()['id']}"
    assert client.get(base + "/status").json()["status"] == "done"
    decisions = b"row,text,action,new_label\n1,nalla padam,remove,\n2,sari padam,remove,\n"
    assert client.post(base + "/decisions", files={"file": ("d.csv", decisions)}).status_code == 200
    response = client.get(base + "/impact?test=test")
    assert response.status_code == 400
    assert "training data is empty" in response.json()["detail"]


def test_impact_removes_temporary_files_after_success():
    dataset_id = None
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "storage"
        try:
            with patch("app.main.STORE", store):
                dataset_id = _create_impact_dataset(client)
                response = client.get(f"/datasets/{dataset_id}/impact")
                assert response.status_code == 200, response.text
                dataset_path = store / dataset_id
                assert list(dataset_path.glob("_impact_*")) == []
                assert (dataset_path / "data.csv").exists()
                assert (dataset_path / "cleaned_dataset.csv").exists()
        finally:
            if dataset_id:
                _remove_dataset_record(dataset_id)


def test_impact_removes_temporary_files_after_model_failure():
    dataset_id = None
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "storage"
        try:
            with patch("app.main.STORE", store):
                dataset_id = _create_impact_dataset(client)
                with patch("app.main.impact", side_effect=ValueError("synthetic model failure")):
                    response = client.get(f"/datasets/{dataset_id}/impact")
                assert response.status_code == 400
                assert "synthetic model failure" in response.json()["detail"]
                assert list((store / dataset_id).glob("_impact_*")) == []
        finally:
            if dataset_id:
                _remove_dataset_record(dataset_id)


def test_upload_limit_at_and_over_configured_size():
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "storage"
        with patch("app.main.STORE", store), patch("app.main.process"):
            exact = client.post(
                "/datasets",
                files={"file": ("exact.csv", b"x" * main_module.MAX_BYTES)},
            )
            assert exact.status_code == 202
            dataset_id = exact.json()["id"]
            original = store / dataset_id / "original.csv"
            assert original.stat().st_size == main_module.MAX_BYTES

            oversized = client.post(
                "/datasets",
                files={"file": ("large.csv", b"x" * (main_module.MAX_BYTES + 1))},
            )
            assert oversized.status_code == 413
            assert list(store.iterdir()) == [store / dataset_id]


def test_empty_csv_and_unsupported_pdf_fail_with_clear_status():
    for filename, content, expected in (
        ("empty.csv", b"", "Column 'text' not found"),
        ("input.pdf", b"%PDF-1.4", "Unsupported file type: .pdf"),
    ):
        response = client.post("/datasets", files={"file": (filename, content)})
        assert response.status_code == 202
        base = f"/datasets/{response.json()['id']}"
        status = client.get(base + "/status").json()
        assert status["status"] == "failed"
        assert expected in status["error"]


def test_database_url_uses_psycopg3_and_keeps_sqlite_fallback():
    with patch.dict("os.environ", {"DATABASE_URL": "postgresql://db.example/postgres"}):
        assert db._database_url().drivername == "postgresql+psycopg"

    with patch.dict("os.environ", {"DATABASE_URL": "postgres://db.example/postgres"}):
        assert db._database_url().drivername == "postgresql+psycopg"

    with patch.dict("os.environ", {}, clear=True):
        assert db._database_url().drivername == "sqlite"


def test_semantic_disabled_works_without_sentence_transformers():
    data = (
        "text,label\n"
        "intha padam romba nalla irukku nanba,pos\n"
        "intha padam romba nalla irukku nanbaa,pos\n"
        "totally unrelated sentence,neg\n"
    ).encode()
    with patch.dict("sys.modules", {"sentence_transformers": None}):
        response = client.post(
            "/datasets",
            files={"file": ("semantic.csv", data)},
            params={"semantic": "false"},
        )
    assert response.status_code == 202
    base = f"/datasets/{response.json()['id']}"
    assert client.get(base + "/status").json()["status"] == "done"
    analysis = client.get(base + "/analysis").json()
    assert analysis["semantic_pairs"] == []
    assert analysis["similar_pairs"][0]["rows"] == [1, 2]


def test_semantic_enabled_without_dependency_reports_install_command():
    data = b"text,label\nTamil text,pos\nEnglish text,neg\n"
    with patch.dict("sys.modules", {"sentence_transformers": None}):
        response = client.post(
            "/datasets",
            files={"file": ("semantic.csv", data)},
            params={"semantic": "true"},
        )
    assert response.status_code == 202
    status = client.get(f"/datasets/{response.json()['id']}/status").json()
    assert status["status"] == "failed"
    assert "sentence-transformers" in status["error"]
    assert "python -m pip install -r requirements.txt" in status["error"]


def test_malformed_upload_parameters_and_interrupted_multipart():
    invalid_parameter = client.post(
        "/datasets",
        files={"file": ("valid.csv", b"text,label\nhello,pos\n")},
        params={"minhash": "not-a-boolean"},
    )
    assert invalid_parameter.status_code == 422

    interrupted = client.post(
        "/datasets",
        content=b"partial form",
        headers={"Content-Type": "multipart/form-data; boundary=missing"},
    )
    assert interrupted.status_code in (400, 422)


def test_repeated_upload_requests_get_distinct_datasets():
    with tempfile.TemporaryDirectory() as tmp:
        store = Path(tmp) / "storage"
        with patch("app.main.STORE", store), patch("app.main.process"):
            first = client.post("/datasets", files={"file": ("data.csv", b"text,label\nx,pos\n")})
            second = client.post("/datasets", files={"file": ("data.csv", b"text,label\nx,pos\n")})
        assert first.status_code == second.status_code == 202
        assert first.json()["id"] != second.json()["id"]


def test_database_insert_failure_removes_upload_and_rolls_back():
    dataset_id = uuid.uuid4().hex
    existing = {
        "id": dataset_id,
        "status": "done",
        "error": None,
        "settings": {"preserve": True},
        "report": {"preserve": True},
    }
    db.add(**existing)
    try:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "storage"
            with patch("app.main.STORE", store), patch(
                "app.main.uuid.uuid4", return_value=SimpleNamespace(hex=dataset_id)
            ):
                with TestClient(app, raise_server_exceptions=False) as failing_client:
                    response = failing_client.post(
                        "/datasets",
                        files={"file": ("data.csv", b"text,label\nuploaded,pos\n")},
                    )
            assert response.status_code == 500
            assert list(store.iterdir()) == []
            record = db.get(dataset_id)
            assert record["status"] == existing["status"]
            assert record["settings"] == existing["settings"]
            assert record["report"] == existing["report"]
    finally:
        _remove_dataset_record(dataset_id)


def test_decision_api_rejects_conflicts_and_invalid_row_ids():
    made = client.post(
        "/datasets",
        files={"file": ("data.csv", b"text,label\nalpha,pos\nbeta,neg\n")},
    )
    assert made.status_code == 202
    base = f"/datasets/{made.json()['id']}"
    assert client.get(base + "/status").json()["status"] == "done"

    conflict = b"row,text,action,new_label\n1,alpha,remove,\n1,alpha,relabel,new\n"
    response = client.post(base + "/decisions", files={"file": ("decisions.csv", conflict)})
    assert response.status_code == 400
    assert "two different decisions" in response.json()["detail"]

    invalid_row = b"row,text,action,new_label\n99,alpha,remove,\n"
    response = client.post(base + "/decisions", files={"file": ("decisions.csv", invalid_row)})
    assert response.status_code == 400
    assert "does not match the source file" in response.json()["detail"]
