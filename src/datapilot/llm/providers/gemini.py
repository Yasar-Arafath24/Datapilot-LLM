import json
from typing import NoReturn

import httpx
from google import genai
from google.genai import errors, types

from datapilot.core.config import settings
from datapilot.core.exceptions import (
    LLMAPIError,
    LLMAuthenticationError,
    LLMConnectionError,
    LLMEmptyResponseError,
    LLMInvalidJSONError,
    LLMRateLimitError,
    LLMRequestError,
    LLMServerError,
    LLMTimeoutError,
)
from datapilot.core.logging import get_logger
from datapilot.llm.models import LLMGenerationResult, LLMUsage, ModelRole
from datapilot.llm.providers.base import LLMProvider

try:
    import aiohttp
except ImportError:
    _AIOHTTP_CONNECTION_ERRORS: tuple[type[Exception], ...] = ()
else:
    _AIOHTTP_CONNECTION_ERRORS = (aiohttp.ClientConnectionError,)

_CONNECTION_ERRORS = (
    httpx.ConnectError,
    ConnectionError,
    OSError,
) + _AIOHTTP_CONNECTION_ERRORS

logger = get_logger(__name__)


class GeminiService(LLMProvider):
    """Service for interacting with Google's Gemini API."""

    def __init__(self) -> None:
        if settings.GEMINI_API_KEY is None:
            raise ValueError(
                "GEMINI_API_KEY is not configured. Add it to your .env file."
            )

        self.client = genai.Client(
            api_key=settings.GEMINI_API_KEY.get_secret_value(),
            http_options=types.HttpOptions(
                timeout=settings.LLM_REQUEST_TIMEOUT_MS,
                retry_options=types.HttpRetryOptions(
                    attempts=settings.LLM_RETRY_ATTEMPTS,
                    initial_delay=1.0,
                    max_delay=8.0,
                    exp_base=2.0,
                    jitter=1.0,
                    http_status_codes=[408, 429, 500, 502, 503, 504, 529],
                ),
            ),
        )
        self.model = settings.LLM_MODEL
        self.fallback_model = settings.LLM_FALLBACK_MODEL

    async def generate_text(self, prompt: str) -> str:
        """Generate text using the configured Gemini model."""

        return (await self.generate_with_usage(prompt)).text

    async def generate_with_usage(self, prompt: str) -> LLMGenerationResult:
        """Generate JSON text and include token usage when Gemini provides it."""

        model = self.model
        model_role: ModelRole = "primary"
        try:
            response = await self._generate_with_error_handling(model, prompt)
        except LLMServerError as error:
            if error.status_code != 503 or self.fallback_model == self.model:
                raise

            logger.warning(
                "llm_primary_model_unavailable",
                model=model,
                fallback_model=self.fallback_model,
                status_code=error.status_code,
            )
            model = self.fallback_model
            model_role = "fallback"
            response = await self._generate_with_error_handling(
                model,
                prompt,
            )

        if response.text is None:
            logger.error("llm_empty_response", model=model)
            raise LLMEmptyResponseError("Gemini returned an empty response.")

        text = response.text.strip()
        if not text:
            logger.error("llm_empty_response", model=model)
            raise LLMEmptyResponseError("Gemini returned an empty response.")

        try:
            json.loads(text)
        except json.JSONDecodeError:
            logger.error("llm_invalid_json_response", model=model)
            raise LLMInvalidJSONError("Gemini returned invalid JSON.") from None

        metadata = response.usage_metadata
        usage = LLMUsage(
            prompt_tokens=metadata.prompt_token_count if metadata else None,
            response_tokens=metadata.candidates_token_count if metadata else None,
            total_tokens=metadata.total_token_count if metadata else None,
            model=response.model_version or model,
            model_role=model_role,
        )
        return LLMGenerationResult(text=text, usage=usage)

    async def _generate_with_error_handling(
        self,
        model: str,
        prompt: str,
    ) -> types.GenerateContentResponse:
        try:
            return await self._generate_content(model, prompt)
        except errors.APIError as error:
            self._raise_api_error(model, error)
        except (httpx.TimeoutException, TimeoutError):
            logger.error("llm_request_timed_out", model=model)
            raise LLMTimeoutError("LLM request timed out.") from None
        except _CONNECTION_ERRORS:
            logger.error("llm_connection_failed", model=model)
            raise LLMConnectionError("Could not connect to the LLM API.") from None

    def _raise_api_error(self, model: str, error: errors.APIError) -> NoReturn:
        if error.code in (401, 403):
            error_type: type[LLMAPIError] = LLMAuthenticationError
            failure_type = "authentication"
        elif error.code == 429:
            error_type = LLMRateLimitError
            failure_type = "rate_limit"
        elif error.code == 408:
            error_type = LLMTimeoutError
            failure_type = "timeout"
        elif error.code >= 500:
            error_type = LLMServerError
            failure_type = "server"
        else:
            error_type = LLMRequestError
            failure_type = "request"

        logger.error(
            "llm_api_request_failed",
            model=model,
            status_code=error.code,
            failure_type=failure_type,
        )
        raise error_type(
            f"LLM API request failed with HTTP {error.code}.",
            status_code=error.code,
        ) from None

    async def _generate_content(
        self, model: str, prompt: str
    ) -> types.GenerateContentResponse:
        return await self.client.aio.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2,
                response_mime_type="application/json",
                max_output_tokens=settings.LLM_MAX_OUTPUT_TOKENS,
            ),
        )
