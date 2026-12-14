import csv
import re
import shutil
import tempfile
import uuid
from pathlib import Path

from . import db
from fastapi import BackgroundTasks, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from mrclean.convert import to_csv
from mrclean.health import health
from mrclean.impact import impact
from mrclean.ingestion import load_csv
from mrclean.pdf_report import write_pdf
from mrclean.pipeline import analyze
from mrclean.reasoning import explain
from mrclean.review import apply_decisions, write_report
from mrclean.splitting import leak_free_train
from mrclean.versioning import compare

STORE = db.STORE
MAX_BYTES = 20 * 1024 * 1024
app = FastAPI(title="Mr.clean API")  # local use only: there is no login


def folder(dataset_id):
    path = STORE / dataset_id
    if not re.fullmatch(r"[0-9a-f]{32}", dataset_id) or not path.is_dir():
        raise HTTPException(404, "Dataset not found")
    return path


def ready(dataset_id):
    path = folder(dataset_id)
    record = db.get(dataset_id)
    if not record or record["status"] != "done":
        raise HTTPException(409, "Analysis is not finished or failed")
    return path, record


def save(upload, target):
    data = upload.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File is larger than 20 MB")
    target.write_bytes(data)


def process(dataset_id, raw, options):
    path = STORE / dataset_id
    text, label, split = options["text"], options["label"], options["split"] or None
    try:
        db.change(dataset_id, status="running")
        to_csv(raw, path / "data.csv")
        report = analyze(path / "data.csv", text, label, split,
                         use_minhash=options["minhash"], semantic=options["semantic"])
        write_report(path / "data.csv", path / "issues_report.csv", text, label, split, report)
        summary = health(report, load_csv(path / "data.csv", text, label)[1], text)
        write_pdf(summary, path / "quality_report.pdf")
        db.change(dataset_id, status="done", report={"analysis": report, "health": summary})
    except Exception as error:
        db.change(dataset_id, status="failed", error=str(error))


@app.post("/datasets", status_code=202)
def create(jobs: BackgroundTasks, file: UploadFile = File(...), text: str = "text",
           label: str = "label", split: str = "", minhash: bool = False, semantic: bool = False):
    dataset_id = uuid.uuid4().hex
    path = STORE / dataset_id
    path.mkdir(parents=True)
    raw = path / ("original" + Path(file.filename or "").suffix.lower())
    try:
        save(file, raw)
        options = {"text": text, "label": label, "split": split, "minhash": minhash, "semantic": semantic}
        db.add(id=dataset_id, status="queued", settings=options)
    except Exception:
        shutil.rmtree(path)
        raise
    jobs.add_task(process, dataset_id, raw, options)
    return {"id": dataset_id, "status": "queued"}


@app.get("/datasets/{dataset_id}/status")
def status(dataset_id: str):
    record = db.get(dataset_id)
    if not record:
        raise HTTPException(404, "Dataset not found")
    return {"status": record["status"], "error": record["error"]}


@app.get("/datasets/{dataset_id}/analysis")
def analysis(dataset_id: str):
    return ready(dataset_id)[1]["report"]["analysis"]


@app.get("/datasets/{dataset_id}/health")
def dashboard(dataset_id: str):
    return ready(dataset_id)[1]["report"]["health"]


@app.post("/datasets/{dataset_id}/decisions")
def decide(dataset_id: str, file: UploadFile = File(...)):
    path, record = ready(dataset_id)
    s = record["settings"]
    save(file, path / "decisions.csv")
    try:
        apply_decisions(path / "data.csv", path / "decisions.csv", path, s["text"], s["label"])
    except Exception as error:
        raise HTTPException(400, str(error))
    return {"status": "applied"}


@app.get("/datasets/{dataset_id}/files/{name}")
def download(dataset_id: str, name: str):
    names = {"issues_report.csv": "issues_report.csv", "cleaned_dataset.csv": "cleaned_dataset.csv",
             "audit_log.json": "audit_log.json", "quality_report.pdf": "quality_report.pdf",
             "original_dataset.csv": "data.csv"}
    if name not in names:
        raise HTTPException(404, "Unknown file")
    target = folder(dataset_id) / names[name]
    if not target.exists():
        raise HTTPException(404, "Not created yet")
    return FileResponse(target, filename=name)


@app.post("/datasets/{dataset_id}/rows/{row}/explain")
def explain_row(dataset_id: str, row: int, issue: str):
    """Sends this one row to an external LLM."""
    path, record = ready(dataset_id)
    s = record["settings"]
    rows = load_csv(path / "data.csv", s["text"], s["label"])[1]
    if not 1 <= row <= len(rows):
        raise HTTPException(404, "Row not found")
    try:
        return {"explanation": explain(issue, [rows[row - 1]])}
    except Exception as error:
        raise HTTPException(503, str(error))


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(Path(__file__).parent / "static" / "index.html")


@app.get("/datasets/{dataset_id}/splits")
def splits(dataset_id: str):
    path, record = ready(dataset_id)
    s = record["settings"]
    if not s.get("split"):
        return {}
    rows = load_csv(path / "data.csv", s["text"], s["label"])[1]
    return {str(i): r.get(s["split"], "") for i, r in enumerate(rows, 1)}


def write_rows(target, columns, rows):
    with open(target, "w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, columns)
        writer.writeheader()
        writer.writerows(rows)


@app.get("/datasets/{dataset_id}/leak_free_dataset.csv")
def leak_free(dataset_id: str, test: str = "test"):
    """Dataset without the non-test rows that are grouped with a test row."""
    path, record = ready(dataset_id)
    s = record["settings"]
    if not s.get("split"):
        raise HTTPException(400, "This dataset was uploaded without a split column")
    columns, rows = load_csv(path / "data.csv", s["text"], s["label"])
    groups = record["report"]["analysis"]["similar_groups"]
    drop = set(leak_free_train(rows, groups, s["split"], test.strip().lower()))
    write_rows(path / "leak_free_dataset.csv", columns, [r for i, r in enumerate(rows, 1) if i not in drop])
    return FileResponse(path / "leak_free_dataset.csv", filename="leak_free_dataset.csv")


@app.get("/datasets/{dataset_id}/impact")
def impact_check(dataset_id: str, test: str = "test"):
    """Same simple model trained on original and cleaned train data, scored on one fixed test set."""
    path, record = ready(dataset_id)
    s = record["settings"]
    if not s.get("split"):
        raise HTTPException(400, "This dataset was uploaded without a split column")
    if not (path / "cleaned_dataset.csv").exists():
        raise HTTPException(409, "Apply your decisions first")
    test = test.strip().lower()
    is_test = lambda r: r[s["split"]].strip().lower() == test
    columns, original = load_csv(path / "data.csv", s["text"], s["label"])
    cleaned = load_csv(path / "cleaned_dataset.csv", s["text"], s["label"])[1]
    with tempfile.TemporaryDirectory(prefix="_impact_", dir=path) as temp_dir:
        temp_path = Path(temp_dir)
        original_train = temp_path / "train_original.csv"
        cleaned_train = temp_path / "train_cleaned.csv"
        test_data = temp_path / "test.csv"
        write_rows(original_train, columns, [r for r in original if not is_test(r)])
        write_rows(cleaned_train, columns, [r for r in cleaned if not is_test(r)])
        write_rows(test_data, columns, [r for r in original if is_test(r)])
        try:
            return impact(original_train, cleaned_train, test_data, s["text"], s["label"])
        except Exception as error:
            raise HTTPException(400, f"Could not compare models: {error}")


@app.get("/compare")
def compare_versions(old: str, new: str):
    """What changed between two uploaded versions (same column names)."""
    old_path, old_record = ready(old)
    new_path, new_record = ready(new)
    s = new_record["settings"]
    try:
        found = compare(old_path / "data.csv", new_path / "data.csv", s["text"], s["label"])
    except Exception as error:
        raise HTTPException(400, f"Could not compare: {error}")
    return {k: {"count": len(v), "examples": v[:20]} for k, v in found.items()}
