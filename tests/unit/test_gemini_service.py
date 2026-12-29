import httpx
import pytest
from google import genai
from google.genai import errors, types
from pydantic import SecretStr

from datapilot.services import gemini_service


def build_mocked_service(
    monkeypatch: pytest.MonkeyPatch,
    handler: httpx.MockTransport,
) -> tuple[gemini_service.GeminiService, httpx.AsyncClient]:
    http_client = httpx.AsyncClient(transport=handler)
    real_client = gemini_service.genai.Client

    def create_client(
        *, api_key: str, http_options: types.HttpOptions
    ) -> genai.Client:
        http_options.httpx_async_client = http_client
        return real_client(api_key=api_key, http_options=http_options)

    monkeypatch.setattr(
        gemini_service.settings,
        "GEMINI_API_KEY",
        SecretStr("test-key"),
    )
    monkeypatch.setattr(gemini_service.settings, "LLM_MODEL", "gemini-3.8-flash")
    monkeypatch.setattr(
        gemini_service.settings,
        "LLM_FALLBACK_MODEL",
        "gemini-3.5-flash-lite",
    )
    monkeypatch.setattr(gemini_service.genai, "Client", create_client)
    return gemini_service.GeminiService(), http_client


def success_response(request: httpx.Request) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "candidates": [
                {
                    "content": {
                        "parts": [{"text": "job extracted"}],
                        "role": "model",
                    },
                    "finishReason": "STOP",
                }
            ]
        },
        request=request,
    )


@pytest.mark.parametrize("status_code", [429, 503])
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
        assert await service.generate_text("extract this job") == "job extracted"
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
        return success_response(request)

    service, http_client = build_mocked_service(
        monkeypatch,
        httpx.MockTransport(handle_request),
    )
    try:
        assert await service.generate_text("extract this job") == "job extracted"
        assert requested_models == ["gemini-3.8-flash"] * 4 + [
            "gemini-3.5-flash-lite"
        ]
    finally:
        await http_client.aclose()


@pytest.mark.parametrize(
    ("status_code", "api_status"),
    [
        (400, "INVALID_ARGUMENT"),
        (401, "UNAUTHENTICATED"),
        (403, "PERMISSION_DENIED"),
    ],
)
@pytest.mark.asyncio
async def test_generate_text_does_not_retry_permanent_client_errors(
    monkeypatch: pytest.MonkeyPatch,
    status_code: int,
    api_status: str,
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
        with pytest.raises(errors.ClientError):
            await service.generate_text("extract this job")
        assert request_count == 1
    finally:
        await http_client.aclose()
