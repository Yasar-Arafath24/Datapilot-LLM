from typing import Protocol, runtime_checkable


@runtime_checkable
class LLMProvider(Protocol):
    """Contract that all LLM providers must implement."""

    async def generate_text(self, prompt: str) -> str:
        """Generate text from the supplied prompt."""
        ...
