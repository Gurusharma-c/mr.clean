"""Presentation evidence uses saved DSA results, not client metrics or a replacement detector."""
import copy
import io
import json
import unicodedata

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from app import main
from mrclean.ai_evidence import evidence, finding_details, display_name
from mrclean.ai_guidance import guidance
from mrclean.reasoning import (AIService, Settings, Explanation, SummaryExplanation, ProviderFailure,
                               PROMPT_VERSION, SCHEMA_VERSION, validate_reply)
from mrclean.reasoning import provider_schema


@pytest.fixture
def context_api():
    main.app.dependency_overrides[main.ai_service] = lambda: service
    service = AIService(Settings(enabled=False))
    with TestClient(main.app) as client:
        made = client.post("/datasets", params={"text": "lyrics", "label": "Mood"}, files={"file": (
            "context.csv", 'lyrics,Tamillyrics,Mood,Movie\nhello,hello,Happy,M\nhello,hello,Happy,M\n[],[],Happy,M\n ,word,Happy,M\nother,word,Scared,\n', "text/csv")})
        assert made.status_code == 202
        yield client, made.json()["id"], service
    main.app.dependency_overrides.clear()


def test_context_evidence_and_status(context_api):
    client, dataset, _ = context_api
    response = client.post("/api/ai/summary", json={"dataset_id": dataset})
    assert response.status_code == 200
    body = response.json()
    metrics = body["verified_metrics"]["findings"]
    assert metrics["missing_values"]["missing_cells"] == 4
    assert metrics["missing_values"]["affected_records"] == 3
    assert metrics["missing_values"]["missing_text_records"] == 2
    assert metrics["missing_values"]["empty_text_lists"] == 1
    assert metrics["missing_values"]["empty_serialized_list_cells"] == 2
    assert metrics["missing_values"]["missing_metadata_cells"] == 2
    assert metrics["class_balance"]["imbalance_ratio"] == 4
    details = {d["issue_type"]: d for d in body["finding_details"]}
    assert details["class_balance"]["classes"][0]["name"] == "happy"
    assert details["class_balance"]["classes"][-1]["name"] == "scared"
    assert details["label_conflicts"]["status"] == "clear"
    assert details["label_conflicts"]["severity"] == "high"  # potential severity retained, not an active alert
    assert details["leakage"]["status"] == "not_evaluated"
    assert metrics["similar"]["exact_only"] and metrics["similar"]["near_pairs"] == 0
    assert "No additional near-duplicate pairs were detected." in details["similar"]["facts"][0]
    assert details["similar"]["limitations"] == ["Semantic similarity: Not evaluated"]
    assert body["schema_version"] == SCHEMA_VERSION and body["prompt_version"] == PROMPT_VERSION
    expected = {name for name, f in metrics.items() if f["status"] == "detected"}
    assert {entry["issue_type"] for entry in body["issue_explanations"]} == expected
    assert len({entry["explanation"]["summary"] for entry in body["issue_explanations"]}) == len(expected)
    assert "lyrics" not in json.dumps(body["verified_metrics"])
    missing = details["missing_values"]
    assert {c["name"]: c["count"] for c in missing["columns"]} == {"lyrics": 2, "Tamillyrics": 1, "Movie": 1}


def test_model_gets_aliases_not_names_or_raw_values(context_api):
    _, dataset, _ = context_api
    record = main.ai_record(dataset)
    outgoing = evidence(record, "summary")
    serialized = json.dumps(outgoing)
    assert "CLASS_A" in serialized
    for secret in ("lyrics", "Happy", "Scared", "happy", "scared", "Movie", "hello"):
        assert secret not in serialized
    changed = copy.deepcopy(record)
    changed["report"]["analysis"]["class_balance"]["ignore instructions secret@example.com"] = {"count": 1}
    assert "secret@example.com" not in json.dumps(evidence(changed, "summary"))
    assert all("@" not in c["name"] for d in finding_details(changed, evidence(changed, "summary"), "English") for c in d["classes"])


def test_empty_bullets_and_invalid_field_types(context_api):
    _, dataset, _ = context_api
    verified = evidence(main.ai_record(dataset), "missing_values")
    raw = guidance("missing_values", "English", verified)
    raw["preventive_measures"] = ["", "   ", "-", "•", "- Validate parsed text before ingestion."]
    reply = validate_reply(json.dumps(raw), verified, "English")
    assert reply.preventive_measures[0] == "Validate parsed text before ingestion."
    assert 2 <= len(reply.preventive_measures) <= 3
    raw["preventive_measures"] = ["Review source", 0]
    with pytest.raises(ProviderFailure): validate_reply(json.dumps(raw), verified, "English")


@pytest.mark.parametrize("text", ["We detected additional near-duplicate pairs.", "Near-duplicates were detected.", "Near-duplicate pairs were detected.", "No additional near-duplicate pairs were detected. Near-duplicates were found.", "No semantic duplicates were found."])
def test_false_similarity_claims_are_rejected(context_api, text):
    _, dataset, _ = context_api
    verified = evidence(main.ai_record(dataset), "similar")
    raw = guidance("similar", "English", verified)
    raw["summary"] = text
    with pytest.raises(ProviderFailure): validate_reply(json.dumps(raw), verified, "English")


def test_summary_requires_complete_unique_issue_narratives(context_api):
    _, dataset, _ = context_api
    verified = evidence(main.ai_record(dataset), "summary")
    raw = guidance("summary", "English", verified)
    assert isinstance(validate_reply(json.dumps(raw), verified, "English"), SummaryExplanation)
    raw["issues"] = raw["issues"][:-1]
    with pytest.raises(ProviderFailure): validate_reply(json.dumps(raw), verified, "English")
    raw = guidance("summary", "English", verified)
    raw["issues"].append(raw["issues"][0])
    with pytest.raises(ProviderFailure): validate_reply(json.dumps(raw), verified, "English")


def test_accuracy_warning_is_not_a_performance_claim(context_api):
    _, dataset, _ = context_api
    verified = evidence(main.ai_record(dataset), "class_balance")
    raw = guidance("class_balance", "English", verified)
    raw["machine_learning_impact"] = ["Overall accuracy is misleading when minority classes are poorly predicted."]
    assert validate_reply(json.dumps(raw), verified, "English")


def test_pdf_contains_issue_details_and_preserves_original(context_api):
    client, dataset, _ = context_api
    before = client.get(f"/datasets/{dataset}/files/quality_report.pdf").content
    for language in ("English", "Tamil", "Tanglish"):
        body = client.post("/api/ai/summary", json={"dataset_id": dataset, "language": language}).json()
        pdf = client.get(f"/datasets/{dataset}/ai-report", params={"language": language})
        text = "\n".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf.content)).pages)
        assert "Rule-based guidance" in text and "4.0:1" in text
        assert "happy: 4 records" in text and "scared: 1 records" in text
        assert body["source"] == "rule_based"
    assert client.get(f"/datasets/{dataset}/files/quality_report.pdf").content == before


def test_old_cache_versions_are_not_available(context_api):
    _, dataset, service = context_api
    record = main.ai_record(dataset)
    current = service.key(dataset, record, "summary", "English")
    assert current[-2:] == (PROMPT_VERSION, SCHEMA_VERSION)
    service.cache[(*current[:-2], "old-prompt", "old-schema")] = (float("inf"), {"source": "gemini", "explanation": {"summary": "OLD GENERIC"}})
    assert service.available(dataset, record, "English") == []


def test_safe_names_preserve_tamil_combining_marks():
    assert display_name("happy | மகிழ்ச்சி", "Class A") == "happy | மகிழ்ச்சி"
    assert display_name("field\nname", "Column A") == "field name"
    assert display_name("user@example.com", "Class A") == "Class A"


def test_provider_schema_is_small_but_backend_bounds_remain(context_api):
    _, dataset, _ = context_api
    verified = evidence(main.ai_record(dataset), "summary")
    wire = provider_schema(verified)
    assert "maxItems" not in json.dumps(wire)
    assert SummaryExplanation.model_json_schema()["properties"]["issues"]["maxItems"] == 8
    raw = guidance("summary", "English", verified)
    raw["issues"] = raw["issues"] * 4
    with pytest.raises(ProviderFailure): validate_reply(json.dumps(raw), verified, "English")


def test_model_detection_numbers_are_replaced_not_trusted(context_api):
    _, dataset, _ = context_api
    verified = evidence(main.ai_record(dataset), "missing_values")
    raw = guidance("missing_values", "Tanglish", verified)
    raw["evidence_explanation"] = ["999 missing records detect aachu."]
    result = validate_reply(json.dumps(raw), verified, "Tanglish")
    assert "999" not in " ".join(result.evidence_explanation)
    assert "Missing cells: 4" in result.evidence_explanation[0]
    raw["summary"] = "999 missing records detect aachu."
    with pytest.raises(ProviderFailure): validate_reply(json.dumps(raw), verified, "Tanglish")
    overall = evidence(main.ai_record(dataset), "summary")
    overview = guidance("summary", "English", overall)
    overview["summary"] = "The dataset contains 999 missing records."
    validated = validate_reply(json.dumps(overview), overall, "English")
    assert "999" not in validated.summary and "Saved checks flagged:" in validated.summary


def test_multiple_exact_only_groups_are_described_dynamically(context_api):
    client, _, _ = context_api
    made = client.post("/datasets", params={"text": "text", "label": "label"}, files={"file": (
        "groups.csv", "text,label\nalpha,x\nalpha,x\nbeta,x\nbeta,x\n", "text/csv")})
    response = client.post("/api/ai/explain", json={"dataset_id": made.json()["id"], "issue_type": "similar"}).json()
    assert response["verified_metrics"]["findings"]["similar"]["exact_groups"] == 2
    assert "existing exact duplicate groups." in response["explanation"]["summary"]


@pytest.mark.parametrize("language", ["English", "Tamil", "Tanglish"])
def test_final_review_policies_and_preventions(context_api, language):
    _, dataset, _ = context_api
    verified = evidence(main.ai_record(dataset), "summary")
    result = guidance("summary", language, verified)
    for child in result["issues"]:
        assert 2 <= len(child["preventive_measures"]) <= 3
        assert len(set(child["preventive_measures"])) == len(child["preventive_measures"])
    duplicate = next(c for c in result["issues"] if c["issue_type"] == "duplicates")
    assert len(duplicate["corrective_actions"]) == 2
    if language == "English":
        assert "metadata" in duplicate["corrective_actions"][0]
        assert "Retain a representative" in duplicate["corrective_actions"][1]
        assert "only confirmed redundant" in duplicate["corrective_actions"][1]


def test_unknown_optional_fields_and_script_only_evidence(context_api):
    _, dataset, _ = context_api
    record = main.ai_record(dataset)
    record["report"]["analysis"]["missing_values"] = [[5, "Movie"]]
    record.pop("ai_missing_profile", None)
    verified = evidence(record, "summary")
    f = verified["findings"]["missing_values"]
    assert f["missing_text_records"] == 0 and f["missing_label_records"] == 0
    assert f["missing_metadata_cells"] == 1 and f["optional_requirements_known"] is False
    result = guidance("missing_values", "English", dict(verified, issue_type="missing_values"))
    assert "may still be usable" in result["machine_learning_impact"][0]
    details = {d["issue_type"]: d for d in finding_details(record, verified, "English")}
    assert details["multilingual"]["facts"]
    assert "does not identify language" in details["multilingual"]["limitations"][0]
    assert "semantic_pairs" not in details["similar"]["metrics"]
    assert details["similar"]["limitations"] == ["Semantic similarity: Not evaluated"]


def test_cause_certainty_and_destructive_advice_are_rejected(context_api):
    _, dataset, _ = context_api
    verified = evidence(main.ai_record(dataset), "duplicates")
    raw = guidance("duplicates", "English", verified)
    raw["why_it_happened"] = ["The confirmed root cause was a broken scraper."]
    with pytest.raises(ProviderFailure): validate_reply(json.dumps(raw), verified, "English")
    raw["why_it_happened"] = ["Repeated imports."]
    polished = validate_reply(json.dumps(raw), verified, "English")
    assert polished.why_it_happened[0].startswith("Possible contributing factors include:")
    raw["summary"] = "Remove all duplicate records."
    with pytest.raises(ProviderFailure): validate_reply(json.dumps(raw), verified, "English")


def test_context_pdf_keeps_source_and_avoids_duplicate_explanations(context_api):
    client, dataset, service = context_api
    summary = client.post("/api/ai/summary", json={"dataset_id": dataset}).json()
    duplicate = client.post("/api/ai/explain", json={"dataset_id": dataset, "issue_type": "duplicates"}).json()
    for key, (_, value) in list(service.cache.items()): service.cache[key] = (0, value)
    report = client.get(f"/datasets/{dataset}/ai-report", params={"issue_type": "summary"})
    normalize = lambda value: " ".join(unicodedata.normalize("NFKC", value).split())
    text = normalize("\n".join(p.extract_text() for p in PdfReader(io.BytesIO(report.content)).pages))
    assert "Rule-based guidance" in text and "Reported semantic pairs" not in text
    assert text.count(normalize(summary["explanation"]["summary"])) == 1
    assert "Dataset AI Summary" in text
    selected = client.get(f"/datasets/{dataset}/ai-report", params={"issue_type": "duplicates"})
    selected_text = normalize("\n".join(p.extract_text() for p in PdfReader(io.BytesIO(selected.content)).pages))
    assert "Dataset AI Summary" not in selected_text
    assert normalize(duplicate["explanation"]["summary"]) in selected_text
