from google import genai
from google.genai import types

from datapilot.core.config import settings


class GeminiService:
    """Service for interacting with Google's Gemini API."""

    def __init__(self) -> None:
        if settings.GEMINI_API_KEY is None:
            raise ValueError(
                "GEMINI_API_KEY is not configured. Add it to your .env file."
            )

        self.client = genai.Client(api_key=settings.GEMINI_API_KEY.get_secret_value())
        self.model = settings.LLM_MODEL

    async def generate_text(self, prompt: str) -> str:
        """Generate text using the configured Gemini model."""

        response = await self.client.aio.models.generate_content(
            model=self.model,
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2,
            ),
        )

        if response.text is None:
            raise ValueError("Gemini returned an empty response.")

        return response.text.strip()
