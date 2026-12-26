import csv
import io
import re
import shutil
import tempfile
import uuid
import time
from pathlib import Path
from typing import Optional

from . import db
from fastapi import BackgroundTasks, FastAPI, File, Header, HTTPException, UploadFile, Depends
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from fastapi.responses import FileResponse, JSONResponse, Response
from mrclean.convert import to_csv
from mrclean.health import health
from mrclean.impact import impact
from mrclean.ingestion import load_csv, load_table, validate_columns
from mrclean.pdf_report import write_pdf
from mrclean.pipeline import analyze
from mrclean.preprocessing import normalize
from mrclean.reasoning import AIService, Category, Language
from mrclean.ai_evidence import missing_profile
from mrclean.review import apply_decisions, write_report
from mrclean import publication
from mrclean.splitting import leak_free_train
from mrclean.versioning import compare

STORE = db.STORE
MAX_BYTES = 20 * 1024 * 1024
app = FastAPI(title="Mr.clean API")  # local use only: there is no login


async def ai_service():
    # Configuration contains backend-only secrets; never serialize the Settings object.
    if not hasattr(app.state, "ai"):
        app.state.ai = AIService()
    return app.state.ai


class AIRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: str = Field(pattern=r"^[0-9a-f]{32}$")
    language: Language = "English"
    retry: bool = False


class AIExplainRequest(AIRequest):
    issue_type: Category


@app.get("/api/ai/status")
async def ai_status(service: AIService = Depends(ai_service)):
    return JSONResponse(service.status(), headers={"Cache-Control": "no-store"})


@app.post("/api/ai/explain")
async def ai_explain(body: AIExplainRequest, service: AIService = Depends(ai_service)):
    record = await run_in_threadpool(ai_record, body.dataset_id)
    return await service.explain(body.dataset_id, record, body.issue_type, body.language, body.retry)


@app.post("/api/ai/summary")
async def ai_summary(body: AIRequest, service: AIService = Depends(ai_service)):
    record = await run_in_threadpool(ai_record, body.dataset_id)
    return await service.explain(body.dataset_id, record, "summary", body.language, body.retry)


@app.get("/datasets/{dataset_id}/ai-report")
async def ai_report(dataset_id: str, language: Language = "English", issue_type: Optional[Category] = None, service: AIService = Depends(ai_service)):
    record = await run_in_threadpool(ai_record, dataset_id)
    # Independent bytes per request; original reports and immutable exports are untouched.
    def render():
        output = io.BytesIO()
        write_pdf(record["report"]["health"], output, service.available(dataset_id, record, language, issue_type))
        return output.getvalue()
    return Response(await run_in_threadpool(render), media_type="application/pdf",
                    headers={"Content-Disposition": 'attachment; filename="quality_report_with_insights.pdf"',
                             "Cache-Control": "no-store"})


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


def ai_record(dataset_id):
    path, record = ready(dataset_id)
    return dict(record, ai_missing_profile=missing_profile(path / "data.csv", record))


def save(upload, target):
    data = upload.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "File is larger than 20 MB")
    target.write_bytes(data)


def process(dataset_id, raw, options):
    path = STORE / dataset_id
    text, label, split = options["text"], options["label"], options["split"] or None
    started = time.perf_counter()
    started_at = time.time()
    timings = {}
    last_update = 0.0

    def progress(stage):
        nonlocal last_update
        now = time.perf_counter()
        if stage.startswith("Comparing similar records (") and now - last_update < 1:
            return
        last_update = now
        state = {"stage": stage, "started_at": started_at, "elapsed_seconds": now - started}
        before = time.perf_counter()
        db.change(dataset_id, status="running", report={"progress": state})
        timings["database_writes"] = timings.get("database_writes", 0) + time.perf_counter() - before

    try:
        progress("Reading dataset")
        before = time.perf_counter()
        to_csv(raw, path / "data.csv")
        timings["conversion"] = time.perf_counter() - before
        report = analyze(path / "data.csv", text, label, split,
                         use_minhash=options["minhash"], semantic=options["semantic"], progress=progress)
        progress("Preparing reports")
        before = time.perf_counter()
        write_report(path / "data.csv", path / "issues_report.csv", text, label, split, report)
        timings["issue_report"] = time.perf_counter() - before
        before = time.perf_counter()
        summary = health(report, load_csv(path / "data.csv", text, label)[1], text)
        timings["health_and_scripts"] = time.perf_counter() - before
        before = time.perf_counter()
        write_pdf(summary, path / "quality_report.pdf")
        timings["pdf_report"] = time.perf_counter() - before
        progress("Saving results")
        completed = {"analysis": report, "health": summary,
                     "progress": {"stage": "Analysis complete", "started_at": started_at,
                                  "completed_at": time.time(),
                                  "elapsed_seconds": time.perf_counter() - started}, "timings": timings}
        # Status and results become visible in the same committed transaction.
        db.change(dataset_id, status="done", error=None, report=completed)
    except Exception as error:
        db.change(dataset_id, status="failed", error=str(error))


@app.post("/datasets/columns")
def inspect_columns(file: UploadFile = File(...)):
    """Inspect a temporary upload without creating or starting an analysis."""
    with tempfile.TemporaryDirectory(prefix="mrclean-columns-") as tmp:
        directory = Path(tmp)
        raw = directory / ("original" + Path(file.filename or "").suffix.lower())
        save(file, raw)
        try:
            to_csv(raw, directory / "data.csv")
            columns, _ = load_table(directory / "data.csv")
            if not columns:
                raise ValueError("The dataset has no column headers.")
        except Exception as error:
            raise HTTPException(400, f"Could not read dataset columns: {error}")
    return {"columns": columns}


@app.post("/datasets", status_code=202)
def create(jobs: BackgroundTasks, file: UploadFile = File(...), text: str = "text",
           label: str = "label", split: str = "", minhash: bool = False, semantic: bool = False):
    for role, column in (("text", text), ("label", label)):
        if not column.strip():
            raise HTTPException(422, f"Select a {role} column before starting analysis.")
    split = split if split.strip() else ""
    dataset_id = uuid.uuid4().hex
    path = STORE / dataset_id
    path.mkdir(parents=True)
    raw = path / ("original" + Path(file.filename or "").suffix.lower())
    try:
        save(file, raw)
        # Validate parseable headers before queueing. Malformed/unsupported files
        # retain the existing asynchronous failed-job response for API clients.
        try:
            to_csv(raw, path / "data.csv")
            columns, _ = load_table(path / "data.csv")
        except (ValueError, csv.Error, UnicodeError, ImportError):
            columns = []
        if columns:
            try:
                validate_columns(columns, text, label, split)
            except ValueError as error:
                raise HTTPException(422, str(error))
        options = {"text": text, "label": label, "split": split, "minhash": minhash, "semantic": semantic}
        db.add(id=dataset_id, status="queued", settings=options,
               report={"progress": {"stage": "Queued", "started_at": time.time(), "elapsed_seconds": 0}})
    except Exception:
        shutil.rmtree(path)
        raise
    jobs.add_task(process, dataset_id, raw, options)
    return {"id": dataset_id, "status": "queued"}


@app.get("/datasets/{dataset_id}/status")
def status(dataset_id: str):
    record = db.get_status(dataset_id)
    if not record:
        raise HTTPException(404, "Dataset not found")
    progress = record["progress"]
    if progress and record["status"] in ("queued", "running"):
        progress = {**progress, "elapsed_seconds": max(0, time.time() - progress["started_at"])}
    return JSONResponse({"status": record["status"], "error": record["error"],
                         "progress": progress}, headers={"Cache-Control": "no-store"})


@app.get("/datasets/{dataset_id}/analysis")
def analysis(dataset_id: str):
    return ready(dataset_id)[1]["report"]["analysis"]


@app.get("/datasets/{dataset_id}/health")
def dashboard(dataset_id: str):
    return ready(dataset_id)[1]["report"]["health"]


@app.post("/datasets/{dataset_id}/decisions")
def decide(dataset_id: str, file: UploadFile = File(...),
           request_id: Optional[str] = Header(default=None, alias="Idempotency-Key", max_length=128)):
    path, record = ready(dataset_id)
    s = record["settings"]
    exported = None
    uncertain = None
    try:
        with tempfile.TemporaryDirectory(prefix="_decisions_", dir=path) as tmp:
            decisions = Path(tmp) / "decisions.csv"
            save(file, decisions)
            try:
                exported = apply_decisions(path / "data.csv", decisions, path, s["text"], s["label"],
                                           request_id=request_id)
            except publication.PublicationUncertainError as error:
                uncertain = error
    except HTTPException:
        raise
    except Exception as error:
        if uncertain is not None:
            uncertain = publication.PublicationUncertainError(
                uncertain.export_id, uncertain.request_id,
                f"{uncertain}; request temporary-file cleanup also failed: {error}")
        elif exported is None:
            raise HTTPException(400, str(error))
        else:
            exported = {**exported, "warnings": [*exported.get("warnings", []),
                        f"Export committed; request temporary-file cleanup needs recovery: {error}"]}
    if uncertain is not None:
        return JSONResponse({"status": "uncertain", "export_id": uncertain.export_id,
                             "request_id": uncertain.request_id, "detail": str(uncertain)}, status_code=503)
    return {"status": "applied", "export_id": exported["export_id"],
            "applied_at": exported["applied_at"], "replayed": exported.get("replayed", False),
            "warnings": exported.get("warnings", [])}


@app.get("/datasets/{dataset_id}/exports")
def export_history(dataset_id: str):
    path, _ = ready(dataset_id)
    return publication.current(path)["history"]


@app.get("/datasets/{dataset_id}/exports/{export_id}/{name}")
def download_export(dataset_id: str, export_id: str, name: str):
    path, _ = ready(dataset_id)
    try:
        target = publication.version_file(path, export_id, name)
    except FileNotFoundError as error:
        raise HTTPException(404, str(error))
    return FileResponse(target, filename=name)


@app.get("/datasets/{dataset_id}/files/{name}")
def download(dataset_id: str, name: str):
    names = {"issues_report.csv": "issues_report.csv", "cleaned_dataset.csv": "cleaned_dataset.csv",
             "audit_log.json": "audit_log.json", "quality_report.pdf": "quality_report.pdf",
             "original_dataset.csv": "data.csv"}
    if name not in names:
        raise HTTPException(404, "Unknown file")
    path = folder(dataset_id)
    if name in {"cleaned_dataset.csv", "audit_log.json"}:
        state = publication.current(path)
        if name == "audit_log.json":
            if state["audit"] is None:
                raise HTTPException(404, "Not created yet")
            return JSONResponse(state["audit"], headers={
                "Content-Disposition": 'attachment; filename="audit_log.json"'})
        target = state["csv"]
        if target is None:
            raise HTTPException(404, "Not created yet")
    else:
        target = path / names[name]
    if not target.exists():
        raise HTTPException(404, "Not created yet")
    return FileResponse(target, filename=name)


@app.post("/datasets/{dataset_id}/rows/{row}/explain")
async def explain_row(dataset_id: str, row: int, issue: str, service: AIService = Depends(ai_service)):
    """Legacy static UI contract, backed by the same aggregate-only grouped service."""
    record = await run_in_threadpool(ai_record, dataset_id)
    if not 1 <= row <= record["report"]["analysis"]["total_records"]:
        raise HTTPException(404, "Row not found")
    # The untrusted client issue description is never forwarded to Gemini.
    result = await service.explain(dataset_id, record, "summary", "English")
    text = result["explanation"]
    message = (result["notice"] + " " if result["notice"] else "Generated by Gemini. ") + text["summary"] + " " + " ".join(text["corrective_actions"])
    if result["source"] == "rule_based":
        # Preserve the legacy unavailable status; its static client displays the safe detail.
        return JSONResponse({"explanation": message, "detail": message, "source": "rule_based"}, status_code=503)
    return {"explanation": message, "source": "gemini"}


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


@app.get("/datasets/{dataset_id}/leakage-removals")
def leakage_removals(dataset_id: str, test: str = "test"):
    """Canonical bulk-removal policy, also used by leak-free CSV export."""
    path, record = ready(dataset_id)
    settings = record["settings"]
    if not settings.get("split"):
        raise HTTPException(400, "This dataset was uploaded without a split column")
    rows = load_csv(path / "data.csv", settings["text"], settings["label"])[1]
    try:
        # Heuristic/semantic candidates remain available for explicit review.
        # Automatic removal is restricted to normalized exact duplicates.
        selected = leak_free_train(rows, record["report"]["analysis"]["exact_duplicates"],
                                   settings["split"], test)
    except ValueError as error:
        raise HTTPException(400, str(error))
    return {"rows": selected}


@app.get("/datasets/{dataset_id}/leak_free_dataset.csv")
def leak_free(dataset_id: str, test: str = "test"):
    """Independent response bytes; only recognized training duplicates are removed."""
    path, record = ready(dataset_id)
    s = record["settings"]
    if not s.get("split"):
        raise HTTPException(400, "This dataset was uploaded without a split column")
    columns, rows = load_csv(path / "data.csv", s["text"], s["label"])
    drop = set(leakage_removals(dataset_id, test)["rows"])
    content = io.StringIO(newline="")
    writer = csv.DictWriter(content, columns)
    writer.writeheader()
    writer.writerows(r for i, r in enumerate(rows, 1) if i not in drop)
    return Response(content=content.getvalue().encode("utf-8"), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="leak_free_dataset.csv"'})


@app.get("/datasets/{dataset_id}/impact")
def impact_check(dataset_id: str, test: str = "test"):
    """Same simple model trained on original and cleaned train data, scored on one fixed test set."""
    path, record = ready(dataset_id)
    s = record["settings"]
    if not s.get("split"):
        raise HTTPException(400, "This dataset was uploaded without a split column")
    cleaned_path = publication.current(path)["csv"]
    if cleaned_path is None:
        raise HTTPException(409, "Apply your decisions first")
    test = test.strip().lower()
    is_test = lambda r: normalize(r.get(s["split"])) == normalize(test)
    columns, original = load_csv(path / "data.csv", s["text"], s["label"])
    cleaned = load_csv(cleaned_path, s["text"], s["label"])[1]
    if not test:
        raise HTTPException(400, "Select a non-empty test split.")
    if any(not normalize(row.get(s["split"])) for row in [*original, *cleaned]):
        raise HTTPException(400, "Fill missing split values before comparing models.")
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
