from google import genai
from google.genai import errors, types

from datapilot.core.config import settings
from datapilot.llm.providers.base import LLMProvider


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
                retry_options=types.HttpRetryOptions(
                    attempts=4,
                    initial_delay=1.0,
                    max_delay=8.0,
                    exp_base=2.0,
                    jitter=1.0,
                    http_status_codes=[408, 429, 500, 502, 503, 504, 529],
                )
            ),
        )
        self.model = settings.LLM_MODEL
        self.fallback_model = settings.LLM_FALLBACK_MODEL

    async def generate_text(self, prompt: str) -> str:
        """Generate text using the configured Gemini model."""

        try:
            response = await self._generate_content(self.model, prompt)
        except errors.ServerError as error:
            if error.code != 503 or self.fallback_model == self.model:
                raise

            response = await self._generate_content(self.fallback_model, prompt)

        if response.text is None:
            raise ValueError("Gemini returned an empty response.")

        return response.text.strip()

    async def _generate_content(
        self, model: str, prompt: str
    ) -> types.GenerateContentResponse:
        return await self.client.aio.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2,
            ),
        )
