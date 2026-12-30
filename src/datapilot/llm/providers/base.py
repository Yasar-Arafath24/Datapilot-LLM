from typing import Protocol, runtime_checkable

from datapilot.llm.models.usage import LLMGenerationResult


@runtime_checkable
class LLMProvider(Protocol):
    """Contract that all LLM providers must implement."""

    async def generate_text(self, prompt: str) -> str:
        """Generate text from the supplied prompt."""
        ...


@runtime_checkable
class LLMUsageProvider(Protocol):
    """Optional capability for providers that return per-request usage."""

    async def generate_with_usage(self, prompt: str) -> LLMGenerationResult:
        """Generate text and return available token usage metadata."""
        ...
