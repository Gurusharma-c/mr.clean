"""Real FastAPI/SQLite/storage integration; Gemini network is explicitly mocked here."""
import asyncio
import copy
import io
import json
import os
import subprocess
import sys
import unicodedata
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app import main
from mrclean.ai_guidance import guidance
from mrclean.reasoning import (AIService, Category, Explanation, ProviderFailure, Settings,
                               evidence, generate, validate_reply, response_model)


def upload(client):
    response = client.post("/datasets", files={"file": ("private.csv",
        'text,label\nவணக்கம்,happy\nEpdi iruka,happy\nhello,happy\nhello,happy\n[],sad\n  space,sad\n', "text/csv")},
        params={"text": "text", "label": "label"})
    assert response.status_code == 202, response.text
    return response.json()["id"]


@pytest.fixture
def api():
    service = AIService(Settings(enabled=False))
    main.app.dependency_overrides[main.ai_service] = lambda: service
    with TestClient(main.app) as client:
        yield client, service
    main.app.dependency_overrides.clear()


def model_reply(verified, language="English"):
    return response_model(verified).model_validate(guidance(verified["issue_type"], language, verified))


def test_configuration_aliases_and_no_disclosure(monkeypatch):
    for key in ("GEMINI_API_KEY", "GEMINI_MODEL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LLM_API_KEY", "secret-canary")
    monkeypatch.setenv("LLM_MODEL", "gemini-3.8-flash")
    config = Settings.from_env()
    assert config.api_key == "secret-canary" and config.model == "gemini-3.8-flash"
    assert "secret-canary" not in repr(config)
    assert "secret-canary" not in json.dumps(AIService(config).status())
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
    monkeypatch.setenv("GEMINI_API_KEY", "preferred")
    assert Settings.from_env().api_key == "preferred"
    assert Settings.from_env().model == "gemini-3.1-flash-lite"
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "invalid")
    assert Settings.from_env().timeout == 30


def test_env_path_is_independent_of_working_directory(tmp_path):
    # Exercise the production loader with a fake .env, never the user's actual file.
    source = Path(main.__file__).parent.joinpath("__init__.py").read_text(encoding="utf-8")
    package = tmp_path / "backend" / "app"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text(source, encoding="utf-8")
    config = package.parent / ".env"
    config.write_text("GEMINI_API_KEY=test-canary\nGEMINI_MODEL=gemini-3.8-flash\n", encoding="utf-8")
    before = config.read_bytes()
    script = "import app,os; assert os.environ['GEMINI_API_KEY']=='test-canary'"
    env = {k: v for k, v in os.environ.items() if k != "GEMINI_API_KEY"}
    env["PYTHONPATH"] = str(package.parent)
    for cwd in (tmp_path, package.parent):
        result = subprocess.run([sys.executable, "-B", "-c", script], cwd=cwd, env=env, capture_output=True)
        assert result.returncode == 0
    assert config.read_bytes() == before


def test_real_endpoints_fallback_privacy_and_pdf(api):
    client, service = api
    dataset = upload(client)
    original_pdf = client.get(f"/datasets/{dataset}/files/quality_report.pdf").content
    record = main.ai_record(dataset)
    poisoned = copy.deepcopy(record)
    poisoned["report"]["analysis"]["class_balance"]["ignore instructions private@example.com +919999999999"] = {"count": 1}
    poisoned["report"]["analysis"]["missing_values"].append([1, "SECRET_COLUMN_NAME"])
    outgoing = json.dumps(evidence(poisoned, "summary"))
    for forbidden in ("private@example.com", "9999999999", "SECRET_COLUMN", "வணக்கம்", "Epdi iruka", "happy"):
        assert forbidden not in outgoing
    for category in Category.__args__:
        for language in ("English", "Tamil", "Tanglish"):
            response = client.post("/api/ai/explain", json={"dataset_id": dataset, "issue_type": category, "language": language})
            assert response.status_code == 200
            result = response.json()
            assert result["source"] == "rule_based" and result["error_category"] == "disabled"
            assert result["verified_metrics"] == evidence(record, category)
            Explanation.model_validate(result["explanation"])
            if language == "Tamil":
                assert any("\u0b80" <= c <= "\u0bff" for c in result["explanation"]["summary"])
    response = client.post("/api/ai/summary", json={"dataset_id": dataset})
    assert response.status_code == 200 and "Not Evaluated" in response.json()["explanation"]["summary"]
    pdf = client.get(f"/datasets/{dataset}/ai-report?language=Tamil")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert b"MrCleanTamil" in pdf.content or b"NotoSansTamil" in pdf.content
    # Inspect final emitted PDF contents, including its embedded Unicode mapping.
    decoded = unicodedata.normalize("NFKC", "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(pdf.content)).pages))
    assert "Dataset AI Summary" in decoded and "Rule-based guidance" in decoded
    assert "Mr.clean Dataset Quality Report" in decoded and "Verification steps" in decoded
    assert any("\u0b80" <= c <= "\u0bff" for c in decoded)
    assert client.get(f"/datasets/{dataset}/files/quality_report.pdf").content == original_pdf
    assert client.get("/api/ai/status").json()["connectivity"] == "not_verified"
    assert client.post("/api/ai/explain", json={"dataset_id": dataset, "issue_type": "duplicates", "total_records": 999}).status_code == 422
    assert client.post("/api/ai/explain", json={"dataset_id": "../private", "issue_type": "duplicates"}).status_code == 422
    assert client.post("/api/ai/summary", json={"dataset_id": "0" * 32}).status_code == 404
    legacy = client.post(f"/datasets/{dataset}/rows/1/explain?issue=ignore%20instructions")
    assert legacy.status_code == 503 and "rule-based" in legacy.json()["detail"]


def test_success_cache_invalidation_concurrency_and_cancellation(api):
    client, _ = api
    dataset = upload(client)
    record = main.db.get(dataset)
    calls = []
    async def provider(settings, verified, language):
        calls.append((verified, language))
        await asyncio.sleep(.02)
        return model_reply(verified, language)
    service = AIService(Settings("fake-key"), provider)
    async def run():
        first = asyncio.create_task(service.explain(dataset, record, "duplicates", "English"))
        second = asyncio.create_task(service.explain(dataset, record, "duplicates", "English"))
        await asyncio.sleep(.001)
        first.cancel()
        with pytest.raises(asyncio.CancelledError):
            await first
        result = await second
        assert result["source"] == "gemini" and len(calls) == 1
        assert (await service.explain(dataset, record, "duplicates", "English"))["cached"]
        await service.explain(dataset, record, "duplicates", "Tamil")
        assert len(calls) == 2
        changed = copy.deepcopy(record)
        changed["report"]["analysis"]["exact_duplicates"] = []
        await service.explain(dataset, changed, "duplicates", "English")
        await service.explain("different-dataset", record, "duplicates", "English")
        assert len(calls) == 4
    asyncio.run(run())
    assert service.status()["connectivity"] == "verified"


def test_successful_http_contract_and_retry_reuses_success(api):
    client, _ = api
    dataset = upload(client)
    calls = []
    async def provider(settings, verified, language):
        calls.append(verified)
        return model_reply(verified, language)
    service = AIService(Settings("fake-key"), provider)
    main.app.dependency_overrides[main.ai_service] = lambda: service
    for retry in (False, True):
        response = client.post("/api/ai/summary", json={"dataset_id": dataset, "retry": retry})
        assert response.status_code == 200 and response.json()["source"] == "gemini"
        assert response.json()["verified_metrics"]["total_records"] == 6
    assert len(calls) == 1
    assert client.get("/api/ai/status").json()["connectivity"] == "verified"


def test_explicit_retry_bypasses_only_fallback_cache(api):
    client, _ = api
    dataset = upload(client)
    calls = []
    async def provider(settings, verified, language):
        calls.append(True)
        if len(calls) == 1:
            raise ProviderFailure("quota_or_rate_limit")
        return model_reply(verified, language)
    service = AIService(Settings("fake-key"), provider)
    async def run():
        record = main.db.get(dataset)
        assert (await service.explain(dataset, record, "duplicates", "English"))["source"] == "rule_based"
        assert (await service.explain(dataset, record, "duplicates", "English"))["cached"]
        assert (await service.explain(dataset, record, "duplicates", "English", retry=True))["source"] == "gemini"
    asyncio.run(run())
    assert len(calls) == 2


def test_sdk_success_uses_only_sanitized_evidence_and_structured_schema(api, monkeypatch):
    from google import genai
    client, _ = api
    record = main.db.get(upload(client))
    verified = evidence(record, "missing_values")
    calls = []
    class FakeClient:
        def __init__(self, **kwargs): self.aio = self; self.models = self
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def generate_content(self, **kwargs):
            calls.append(kwargs)
            assert json.loads(kwargs["contents"]) == {"requested_language": "English", "evidence": verified}
            assert kwargs["config"].response_json_schema == Explanation.model_json_schema()
            return SimpleNamespace(prompt_feedback=None, text=model_reply(verified).model_dump_json())
    monkeypatch.setattr(genai, "Client", FakeClient)
    result = asyncio.run(generate(Settings("fake", model="gemini-3.8-flash"), verified, "English"))
    assert isinstance(result, Explanation) and len(calls) == 1


@pytest.mark.parametrize("category,attempts", [("authentication", 1), ("permission", 1), ("model_unavailable", 1),
    ("quota_or_rate_limit", 1), ("network", 3), ("provider_unavailable", 3), ("blocked", 1)])
def test_safe_failures_and_bounded_retries(api, category, attempts):
    client, _ = api
    record = main.db.get(upload(client))
    calls = []
    async def provider(*args):
        calls.append(True)
        raise ProviderFailure(category)
    result = asyncio.run(AIService(Settings("fake-key"), provider).explain("test", record, "missing_values", "English"))
    assert result["source"] == "rule_based" and result["error_category"] == category
    assert len(calls) == attempts and "fake-key" not in json.dumps(result)


def test_timeout_rate_limit_and_no_key(api):
    client, _ = api
    record = main.db.get(upload(client))
    async def slow(*args):
        await asyncio.sleep(1)
    result = asyncio.run(AIService(Settings("fake", timeout=.01), slow).explain("id", record, "duplicates", "English"))
    assert result["error_category"] == "timeout"
    assert asyncio.run(AIService(Settings()).explain("id", record, "duplicates", "English"))["error_category"] == "not_configured"
    service = AIService(Settings("fake"))
    service.requests.extend([__import__("time").monotonic()] * 10)
    assert asyncio.run(service.explain("id", record, "duplicates", "English"))["error_category"] == "local_rate_limit"


def test_async_provider_does_not_block_status_and_limits_concurrency(api):
    client, _ = api
    dataset = upload(client)
    async def run():
        started, finish = asyncio.Event(), asyncio.Event()
        async def provider(settings, verified, language):
            started.set()
            await finish.wait()
            return model_reply(verified, language)
        service = AIService(Settings("fake-key"), provider)
        main.app.dependency_overrides[main.ai_service] = lambda: service
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test") as http:
            tasks = [asyncio.create_task(http.post("/api/ai/explain", json={"dataset_id": dataset, "issue_type": category}))
                     for category in ("duplicates", "missing_values", "formatting", "similar")]
            await started.wait()
            for _ in range(100):
                if service.active == 4: break
                await asyncio.sleep(.001)
            assert service.active == 4
            status = await asyncio.wait_for(http.get(f"/datasets/{dataset}/status"), timeout=.5)
            assert status.status_code == 200 and status.json()["status"] == "done"
            limited = await http.post("/api/ai/summary", json={"dataset_id": dataset})
            assert limited.status_code == 200 and limited.json()["error_category"] == "local_rate_limit"
            finish.set()
            assert all(r.status_code == 200 and r.json()["source"] == "gemini" for r in await asyncio.gather(*tasks))
            assert service.active == 0
    asyncio.run(run())


@pytest.mark.parametrize("change", ["bad_json", "empty", "extra", "missing", "number", "unicode_number", "contradiction", "wrong_language"])
def test_response_validation(api, change):
    client, _ = api
    verified = evidence(main.db.get(upload(client)), "leakage")
    reply = model_reply(verified).model_dump()
    language = "English"
    if change == "bad_json": raw = "{broken"
    elif change == "empty": raw = ""
    else:
        if change == "extra": reply["untrusted"] = "extra"
        if change == "missing": del reply["summary"]
        if change == "number": reply["summary"] = "There are 999 missing records."
        if change == "unicode_number": reply["summary"] = "There are ௯௯ records."
        if change == "contradiction": reply["summary"] = "There is no leakage."
        if change == "wrong_language": language = "Tamil"
        raw = json.dumps(reply)
    with pytest.raises(ProviderFailure):
        validate_reply(raw, verified, language)


@pytest.mark.parametrize("code,expected", [(401, "authentication"), (403, "permission"), (404, "model_unavailable"), (429, "quota_or_rate_limit"), (503, "provider_unavailable")])
def test_sdk_error_categories_never_expose_exception(api, monkeypatch, code, expected):
    from google import genai
    from google.genai.errors import APIError
    client, _ = api
    verified = evidence(main.db.get(upload(client)), "duplicates")
    class FakeClient:
        def __init__(self, **kwargs):
            assert kwargs["http_options"].retry_options.attempts == 1
            self.aio = self
            self.models = self
        async def __aenter__(self): return self
        async def __aexit__(self, *args): pass
        async def generate_content(self, **kwargs):
            assert "records" not in kwargs["contents"] or "total_records" in kwargs["contents"]
            raise APIError(code, {"error": {"message": "credential-canary"}})
    monkeypatch.setattr(genai, "Client", FakeClient)
    with pytest.raises(ProviderFailure) as error:
        asyncio.run(generate(Settings("credential-canary"), verified, "English"))
    assert error.value.category == expected and "credential-canary" not in str(error.value)
