import io
import json
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import app.main as main_module

client = TestClient(main_module.app)


@pytest.mark.parametrize("text,label", [
    ("Tanglishlyrics", "Mood"), ("Movie", "Mood"), ("Text", "Label"),
    ("arbitrary content", "custom target"),
])
def test_detect_and_validate_custom_columns(text, label):
    data = f"{text},{label},partition\nhello,pos,train\n".encode()
    preview = client.post("/datasets/columns", files={"file": ("data.csv", data)})
    assert preview.status_code == 200, preview.text
    assert preview.json()["columns"] == [text, label, "partition"]
    assert list(main_module.STORE.iterdir()) == []
    made = client.post("/datasets", files={"file": ("data.csv", data)},
                       params={"text": text, "label": label})
    assert made.status_code == 202, made.text
    assert client.get(f"/datasets/{made.json()['id']}/status").json()["status"] == "done"


@pytest.mark.parametrize("params", [
    {"text": "", "label": "Mood"}, {"text": " ", "label": "Mood"},
    {"text": "Movie", "label": ""}, {"text": "missing", "label": "Mood"},
    {"text": "Movie", "label": "Mood", "split": "absent"},
])
def test_invalid_selection_never_starts_analysis(params):
    with patch("app.main.process") as process:
        response = client.post("/datasets", files={"file": ("data.csv", b"Movie,Mood\nhello,pos\n")},
                               params=params)
    assert response.status_code == 422
    assert isinstance(response.json()["detail"], str)
    process.assert_not_called()
    assert list(main_module.STORE.iterdir()) == []


@pytest.mark.parametrize("filename,data", [
    ("data.tsv", b"Tanglishlyrics\tMood\nhello\tpos\n"),
    ("data.json", b'[{"Tanglishlyrics":"hello","Mood":"pos"}]'),
    ("data.jsonl", b'{"Tanglishlyrics":"hello","Mood":"pos"}\n'),
])
def test_format_column_detection(filename, data):
    response = client.post("/datasets/columns", files={"file": (filename, data)})
    assert response.status_code == 200, response.text
    assert response.json()["columns"] == ["Tanglishlyrics", "Mood"]


def test_xlsx_column_detection():
    from openpyxl import Workbook
    workbook = Workbook()
    workbook.active.append(["Movie", "Mood"])
    workbook.active.append(["hello", "pos"])
    stream = io.BytesIO()
    workbook.save(stream)
    response = client.post("/datasets/columns", files={"file": ("data.xlsx", stream.getvalue())})
    assert response.status_code == 200, response.text
    assert response.json()["columns"] == ["Movie", "Mood"]


@pytest.mark.parametrize("data", [b"", b"Movie,Mood,Movie\nx,p,y\n", b"Movie, \nx,p\n"])
def test_invalid_preview_creates_no_dataset(data):
    response = client.post("/datasets/columns", files={"file": ("data.csv", data)})
    assert response.status_code == 400
    assert list(main_module.STORE.iterdir()) == []


def test_missing_cells_and_canonical_leakage_removals():
    data = b"body,target,partition\nhello,pos,test\nhello,pos,train\nhello,pos\nother,neg,validation\n"
    made = client.post("/datasets", files={"file": ("data.csv", data)},
                       params={"text": "body", "label": "target", "split": "partition"})
    assert made.status_code == 202
    base = f"/datasets/{made.json()['id']}"
    assert client.get(base + "/status").json()["status"] == "done"
    assert client.get(base + "/leakage-removals").json() == {"rows": [2]}
    assert client.get(base + "/leakage-removals?test=absent").json() == {"rows": []}
    assert client.get(base + "/leakage-removals?test=").status_code == 400
    assert client.get(base + "/splits").json()["3"] == ""
    assert [3, "partition"] in client.get(base + "/analysis").json()["missing_values"]
    exported = client.get(base + "/leak_free_dataset.csv").text
    assert exported.count("hello") == 2


def test_export_history_and_invalid_decisions_preserve_previous_outputs():
    data = b"body,target\nhello,pos\nhello,pos\n"
    made = client.post("/datasets", files={"file": ("data.csv", data)},
                       params={"text": "body", "label": "target"})
    base = f"/datasets/{made.json()['id']}"
    assert client.get(base + "/exports").json() == []
    decisions = b"row,text,action,new_label\n2,hello,remove,\n"
    for _ in range(2):
        response = client.post(base + "/decisions", files={"file": ("decisions.csv", decisions)})
        assert response.status_code == 200, response.text
    history = client.get(base + "/exports").json()
    assert len(history) == 2
    assert history[0]["export_id"] != history[1]["export_id"]
    for entry in history:
        prefix = base + "/exports/" + entry["export_id"]
        assert client.get(prefix + "/cleaned_dataset.csv").text.count("hello") == 1
        assert client.get(prefix + "/audit_log.json").json() == entry
    before = client.get(base + "/files/audit_log.json").content
    bad = b"row,text,action,new_label\n9,hello,remove,\n"
    assert client.post(base + "/decisions", files={"file": ("bad.csv", bad)}).status_code == 400
    assert client.get(base + "/files/audit_log.json").content == before
    assert client.get(base + "/files/original_dataset.csv").content == data


def test_empty_decisions_export_and_missing_text_health():
    made = client.post("/datasets", files={"file": ("data.csv", b"target,body\npos\n")},
                       params={"text": "body", "label": "target"})
    base = f"/datasets/{made.json()['id']}"
    assert client.get(base + "/status").json()["status"] == "done"
    assert client.get(base + "/health").json()["missing_cells"] == 1
    response = client.post(base + "/decisions",
                           files={"file": ("decisions.csv", b"row,text,action,new_label\n")})
    assert response.status_code == 200, response.text
    assert client.get(base + "/files/audit_log.json").json()["decisions"] == []
