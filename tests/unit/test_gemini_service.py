import json
from unittest.mock import Mock

import httpx
import pytest
from google import genai
from google.genai import types
from pydantic import SecretStr

from datapilot.core.exceptions import (
    LLMAuthenticationError,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMInvalidJSONError,
    LLMRateLimitError,
    LLMRequestError,
    LLMServerError,
    LLMTimeoutError,
)
from datapilot.llm.models import parse_job_extraction_response
from datapilot.llm.providers import gemini

EXPECTED_JOB_JSON = {
    "job_title": "Python Developer",
    "company_name": "ABC Technologies",
    "job_location": "Chennai, India",
    "employment_type": None,
    "technical_skills": ["Python", "SQL", "REST APIs"],
    "experience_requirements": "1-2 years",
    "salary_information": None,
    "application_url": None,
}


def build_mocked_service(
    monkeypatch: pytest.MonkeyPatch,
    handler: httpx.MockTransport,
) -> tuple[gemini.GeminiService, httpx.AsyncClient]:
    http_client = httpx.AsyncClient(transport=handler)
    real_client = gemini.genai.Client

    def create_client(*, api_key: str, http_options: types.HttpOptions) -> genai.Client:
        http_options.httpx_async_client = http_client
        retry_options = http_options.retry_options
        assert retry_options is not None
        assert retry_options.attempts == gemini.settings.LLM_RETRY_ATTEMPTS
        assert http_options.timeout == gemini.settings.LLM_REQUEST_TIMEOUT_MS
        retry_options.initial_delay = 0.001
        retry_options.max_delay = 0.001
        retry_options.jitter = 0
        return real_client(api_key=api_key, http_options=http_options)

    monkeypatch.setattr(
        gemini.settings,
        "GEMINI_API_KEY",
        SecretStr("test-key"),
    )
    monkeypatch.setattr(gemini.settings, "LLM_MODEL", "gemini-3.8-flash")
    monkeypatch.setattr(
        gemini.settings,
        "LLM_FALLBACK_MODEL",
        "gemini-3.5-flash-lite",
    )
    monkeypatch.setattr(gemini.genai, "Client", create_client)
    return gemini.GeminiService(), http_client


def success_response(
    request: httpx.Request,
    response_text: str | None = json.dumps(EXPECTED_JOB_JSON),
    usage_metadata: dict[str, int] | None = None,
    model_version: str | None = None,
) -> httpx.Response:
    parts = [] if response_text is None else [{"text": response_text}]
    response_body: dict[str, object] = {
        "candidates": [
            {
                "content": {
                    "parts": parts,
                    "role": "model",
                },
                "finishReason": "STOP",
            }
        ]
    }
    if usage_metadata is not None:
        response_body["usageMetadata"] = usage_metadata
    if model_version is not None:
        response_body["modelVersion"] = model_version
    return httpx.Response(200, json=response_body, request=request)


@pytest.mark.asyncio
async def test_generate_text_requests_and_returns_valid_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handle_request(request: httpx.Request) -> httpx.Response:
        request_body = json.loads(request.content)
        assert request_body["generationConfig"]["responseMimeType"] == (
            "application/json"
        )
        assert request_body["generationConfig"]["maxOutputTokens"] == (
            gemini.settings.LLM_MAX_OUTPUT_TOKENS
        )
        return success_response(request)

    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(handle_request),
    )
    try:
        response_text = await service.generate_text("Extract the job as JSON.")
        job = parse_job_extraction_response(response_text)
        assert job.model_dump(mode="json") == EXPECTED_JOB_JSON
    finally:
        await http_client.aclose()


@pytest.mark.asyncio
async def test_generate_with_usage_extracts_sdk_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    usage_metadata = {
        "promptTokenCount": 17,
        "candidatesTokenCount": 9,
        "totalTokenCount": 26,
    }
    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(
            lambda request: success_response(
                request,
                usage_metadata=usage_metadata,
                model_version="gemini-primary-version",
            )
        ),
    )
    try:
        generation = await service.generate_with_usage("Extract the job as JSON.")

        assert json.loads(generation.text) == EXPECTED_JOB_JSON
        assert generation.usage is not None
        assert generation.usage.prompt_tokens == 17
        assert generation.usage.response_tokens == 9
        assert generation.usage.total_tokens == 26
        assert generation.usage.model == "gemini-primary-version"
        assert generation.usage.model_role == "primary"
    finally:
        await http_client.aclose()


@pytest.mark.asyncio
async def test_generate_with_usage_preserves_zero_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    zero_service, zero_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(
            lambda request: success_response(
                request,
                usage_metadata={
                    "promptTokenCount": 0,
                    "candidatesTokenCount": 0,
                    "totalTokenCount": 0,
                },
            )
        ),
    )
    try:
        zero_generation = await zero_service.generate_with_usage("prompt")
        assert zero_generation.usage is not None
        assert zero_generation.usage.prompt_tokens == 0
        assert zero_generation.usage.response_tokens == 0
        assert zero_generation.usage.total_tokens == 0
    finally:
        await zero_client.aclose()


@pytest.mark.asyncio
async def test_generate_with_usage_handles_missing_metadata(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    missing_service, missing_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(success_response),
    )
    try:
        missing_generation = await missing_service.generate_with_usage("prompt")
        assert missing_generation.usage is not None
        assert missing_generation.usage.prompt_tokens is None
        assert missing_generation.usage.response_tokens is None
        assert missing_generation.usage.total_tokens is None
        assert missing_generation.usage.model == "gemini-3.8-flash"
        assert missing_generation.usage.model_role == "primary"
    finally:
        await missing_client.aclose()


@pytest.mark.parametrize("status_code", [408, 429, 500, 503])
@pytest.mark.asyncio
async def test_generate_text_retries_transient_status(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
) -> None:
    request_count = 0

    def handle_request(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        if request_count == 1:
            return httpx.Response(
                status_code,
                json={
                    "error": {
                        "code": status_code,
                        "message": "temporary error",
                        "status": "UNAVAILABLE",
                    }
                },
                request=request,
            )
        return success_response(request)

    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(handle_request),
    )
    try:
        response_text = await service.generate_text("extract this job")
        assert json.loads(response_text) == EXPECTED_JOB_JSON
        assert request_count == 2
    finally:
        await http_client.aclose()


@pytest.mark.asyncio
async def test_generate_text_falls_back_after_primary_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    requested_models: list[str] = []

    def handle_request(request: httpx.Request) -> httpx.Response:
        model = request.url.path.split("/models/", 1)[1].split(":", 1)[0]
        requested_models.append(model)
        if model == "gemini-3.8-flash":
            return httpx.Response(
                503,
                json={
                    "error": {
                        "code": 503,
                        "message": "temporary error",
                        "status": "UNAVAILABLE",
                    }
                },
                request=request,
            )
        return success_response(
            request,
            usage_metadata={
                "promptTokenCount": 23,
                "candidatesTokenCount": 11,
                "totalTokenCount": 34,
            },
            model_version="gemini-fallback-version",
        )

    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(handle_request),
    )
    try:
        generation = await service.generate_with_usage("extract this job")
        assert json.loads(generation.text) == EXPECTED_JOB_JSON
        assert generation.usage is not None
        assert generation.usage.prompt_tokens == 23
        assert generation.usage.response_tokens == 11
        assert generation.usage.total_tokens == 34
        assert generation.usage.model == "gemini-fallback-version"
        assert generation.usage.model_role == "fallback"
        assert requested_models == ["gemini-3.8-flash"] * 4 + ["gemini-3.5-flash-lite"]
    finally:
        await http_client.aclose()


@pytest.mark.parametrize("response_text", [None, "", "   "])
@pytest.mark.asyncio
async def test_generate_text_rejects_empty_response(
    monkeypatch: pytest.MonkeyPatch,
    response_text: str | None,
) -> None:
    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(lambda request: success_response(request, response_text)),
    )
    try:
        with pytest.raises(LLMEmptyResponseError, match="empty response"):
            await service.generate_text("extract this job")
    finally:
        await http_client.aclose()


@pytest.mark.asyncio
async def test_generate_text_rejects_malformed_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(
            lambda request: success_response(request, "{not valid JSON")
        ),
    )
    try:
        with pytest.raises(LLMInvalidJSONError, match="invalid JSON"):
            await service.generate_text("extract this job")
    finally:
        await http_client.aclose()


@pytest.mark.parametrize(
    ("status_code", "api_status", "expected_error"),
    [
        (400, "INVALID_ARGUMENT", LLMRequestError),
        (401, "UNAUTHENTICATED", LLMAuthenticationError),
        (403, "PERMISSION_DENIED", LLMAuthenticationError),
    ],
)
@pytest.mark.asyncio
async def test_generate_text_does_not_retry_permanent_client_errors(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    api_status: str,
    expected_error: type[Exception],
) -> None:
    request_count = 0

    def handle_request(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(
            status_code,
            json={
                "error": {
                    "code": status_code,
                    "message": "malformed request",
                    "status": api_status,
                }
            },
            request=request,
        )

    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(handle_request),
    )
    try:
        with pytest.raises(expected_error):
            await service.generate_text("extract this job")
        assert request_count == 1
    finally:
        await http_client.aclose()


@pytest.mark.parametrize(
    ("transport_error", "expected_error"),
    [
        (httpx.ReadTimeout, LLMTimeoutError),
        (httpx.ConnectError, LLMConnectionError),
    ],
)
@pytest.mark.asyncio
async def test_generate_text_retries_temporary_transport_failures(
    monkeypatch: pytest.MonkeyPatch,
    transport_error: type[httpx.TransportError],
    expected_error: type[Exception],
) -> None:
    request_count = 0

    def handle_request(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        if request_count == 1:
            raise transport_error("temporary transport failure", request=request)
        return success_response(request)

    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(handle_request),
    )
    try:
        response_text = await service.generate_text("extract this job")
        assert json.loads(response_text) == EXPECTED_JOB_JSON
        assert request_count == 2
    finally:
        await http_client.aclose()


@pytest.mark.parametrize(
    ("failure", "expected_error"),
    [
        ("server", LLMServerError),
        ("timeout", LLMTimeoutError),
        ("http_timeout", LLMTimeoutError),
        ("connection", LLMConnectionError),
    ],
)
@pytest.mark.asyncio
async def test_generate_text_propagates_retry_exhaustion(
    monkeypatch: pytest.MonkeyPatch,
    failure: str,
    expected_error: type[Exception],
) -> None:
    request_count = 0
    monkeypatch.setattr(gemini.settings, "LLM_RETRY_ATTEMPTS", 2)

    def handle_request(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        if failure == "server":
            return httpx.Response(
                500,
                json={
                    "error": {
                        "code": 500,
                        "message": "temporary error",
                        "status": "INTERNAL",
                    }
                },
                request=request,
            )
        if failure == "timeout":
            raise httpx.ReadTimeout("timeout", request=request)
        if failure == "http_timeout":
            return httpx.Response(
                408,
                json={
                    "error": {
                        "code": 408,
                        "message": "request timed out",
                        "status": "REQUEST_TIMEOUT",
                    }
                },
                request=request,
            )
        raise httpx.ConnectError("connection failed", request=request)

    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(handle_request),
    )
    logger = Mock()
    monkeypatch.setattr(gemini, "logger", logger)
    try:
        with pytest.raises(expected_error):
            await service.generate_text("confidential source content")
        assert request_count == 2
        if failure == "server":
            assert logger.error.call_args.args[0] == "llm_api_request_failed"
            assert "confidential source content" not in repr(logger.mock_calls)
    finally:
        await http_client.aclose()


@pytest.mark.asyncio
async def test_generate_text_propagates_rate_limit_after_retries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    request_count = 0
    monkeypatch.setattr(gemini.settings, "LLM_RETRY_ATTEMPTS", 2)

    def handle_request(request: httpx.Request) -> httpx.Response:
        nonlocal request_count
        request_count += 1
        return httpx.Response(
            429,
            json={
                "error": {
                    "code": 429,
                    "message": "rate limited",
                    "status": "RESOURCE_EXHAUSTED",
                }
            },
            request=request,
        )

    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(handle_request),
    )
    try:
        with pytest.raises(LLMRateLimitError) as error:
            await service.generate_text("extract this job")
        assert error.value.status_code == 429
        assert request_count == 2
    finally:
        await http_client.aclose()
