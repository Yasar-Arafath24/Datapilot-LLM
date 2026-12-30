from dataclasses import dataclass
from typing import Literal

ModelRole = Literal["primary", "fallback"]


@dataclass(frozen=True, slots=True)
class LLMUsage:
    """Provider-independent token usage and model metadata for one generation."""

    prompt_tokens: int | None
    response_tokens: int | None
    total_tokens: int | None
    model: str
    model_role: ModelRole


@dataclass(frozen=True, slots=True)
class LLMGenerationResult:
    """Generated text and optional usage metadata."""

    text: str
    usage: LLMUsage | None = None
