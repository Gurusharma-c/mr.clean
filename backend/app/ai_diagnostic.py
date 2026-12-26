"""Operator-only diagnostic: python -m app.ai_diagnostic. No HTTP diagnostic or database access."""
import asyncio
import json
import tempfile
import httpx
from pathlib import Path

from mrclean.health import health
from mrclean.ingestion import load_csv
from mrclean.pipeline import analyze
from mrclean.reasoning import AIService, Settings


async def diagnostic():
    from google import genai
    from google.genai import types, errors
    settings = Settings.from_env()
    service = AIService(settings)
    result = {"configuration": service.status(), "model_available": False, "languages": []}
    if not settings.api_key or not settings.enabled:
        result["error_category"] = "disabled_or_not_configured"
        return result
    try:
        async with genai.Client(api_key=settings.api_key, http_options=types.HttpOptions(
                timeout=int(settings.timeout * 1000), retry_options=types.HttpRetryOptions(attempts=1))).aio as client:
            model = await client.models.get(model=settings.model)
            result["model_available"] = True
            result["supports_generate_content"] = "generateContent" in (model.supported_actions or [])
    except errors.APIError as error:
        result["error_category"] = {401: "authentication", 403: "permission", 404: "model_unavailable",
                                    429: "quota_or_rate_limit"}.get(error.code, "provider_error")
        return result
    except (OSError, TimeoutError, httpx.TransportError):
        result["error_category"] = "network_or_timeout"
        return result
    # Tiny synthetic data stays local. Only aggregate evidence reaches Gemini.
    with tempfile.TemporaryDirectory(prefix="mrclean-ai-diagnostic-") as root:
        path = Path(root) / "synthetic.csv"
        path.write_text('text,label\nhello,positive\nhello,positive\n,negative\n', encoding="utf-8")
        analysis = analyze(path, "text", "label")
        record = {"settings": {"text": "text", "label": "label"}, "report": {
            "analysis": analysis, "health": health(analysis, load_csv(path, "text", "label")[1], "text")}}
        for language in ("English", "Tamil", "Tanglish"):
            reply = await service.explain("diagnostic", record, "missing_values", language)
            cached = await service.explain("diagnostic", record, "missing_values", language)
            result["languages"].append({"language": language, "source": reply["source"],
                "error_category": reply["error_category"], "cache_hit": cached["cached"],
                "explanation": reply["explanation"]})
            if reply["error_category"]:
                break
    result["configuration"] = service.status()
    return result


if __name__ == "__main__":
    # Never print exception messages: SDK exceptions can contain credentials/URLs.
    try:
        print(json.dumps(asyncio.run(diagnostic()), ensure_ascii=True, indent=2))
    except Exception:
        print(json.dumps({"error_category": "diagnostic_failed", "live_success": False}))
