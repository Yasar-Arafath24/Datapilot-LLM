import asyncio
from collections.abc import Sequence
from dataclasses import dataclass

from datapilot.core.config import settings
from datapilot.core.logging import get_logger
from datapilot.llm.models import (
    JobExtraction,
    LLMGenerationResult,
    LLMUsage,
    parse_job_extraction_response,
)
from datapilot.llm.prompts.job_extraction import build_job_extraction_prompt
from datapilot.llm.providers.base import LLMProvider, LLMUsageProvider

logger = get_logger(__name__)


@dataclass(frozen=True, slots=True)
class JobExtractionOutcome:
    """A successful extraction or the exception from one failed page."""

    result: JobExtraction | None = None
    error: Exception | None = None
    usage: LLMUsage | None = None

    def __post_init__(self) -> None:
        if (self.result is None) == (self.error is None):
            raise ValueError("An outcome must contain exactly one of result or error.")

    @property
    def succeeded(self) -> bool:
        return self.error is None


class JobExtractionService:
    """Run typed job extractions through a shared asynchronous LLM provider."""

    def __init__(
        self,
        provider: LLMProvider,
        max_concurrency: int | None = None,
    ) -> None:
        active_concurrency = (
            settings.LLM_MAX_CONCURRENCY if max_concurrency is None else max_concurrency
        )
        if active_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")

        self._provider = provider
        self._max_concurrency = active_concurrency

    async def extract(self, page_content: str) -> JobExtraction:
        """Generate and validate one job extraction."""

        outcome = await self.extract_with_usage(page_content)
        if outcome.error is not None:
            raise outcome.error
        assert outcome.result is not None
        return outcome.result

    async def extract_with_usage(self, page_content: str) -> JobExtractionOutcome:
        """Extract one page and return its available usage metadata."""

        try:
            prompt = build_job_extraction_prompt(page_content)
            generation = await self._generate(prompt)
        except Exception as error:
            return JobExtractionOutcome(error=error)

        try:
            result = parse_job_extraction_response(generation.text)
        except Exception as error:
            return JobExtractionOutcome(error=error, usage=generation.usage)

        return JobExtractionOutcome(result=result, usage=generation.usage)

    async def _generate(self, prompt: str) -> LLMGenerationResult:
        if isinstance(self._provider, LLMUsageProvider):
            return await self._provider.generate_with_usage(prompt)

        return LLMGenerationResult(
            text=await self._provider.generate_text(prompt),
        )

    async def extract_many(
        self,
        pages: Sequence[str],
    ) -> list[JobExtractionOutcome]:
        """Extract pages concurrently, returning each failure with its outcome."""

        outcomes: list[JobExtractionOutcome | None] = [None] * len(pages)
        pending: dict[asyncio.Task[JobExtractionOutcome], int] = {}
        next_index = 0

        try:
            while next_index < len(pages) or pending:
                while next_index < len(pages) and len(pending) < self._max_concurrency:
                    task = asyncio.create_task(
                        self.extract_with_usage(pages[next_index]),
                        name=f"job-extraction-{next_index}",
                    )
                    pending[task] = next_index
                    next_index += 1

                completed, _ = await asyncio.wait(
                    pending,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in completed:
                    index = pending.pop(task)
                    try:
                        outcome = task.result()
                    except asyncio.CancelledError:
                        raise
                    except Exception as error:
                        outcome = JobExtractionOutcome(error=error)
                        outcomes[index] = outcome
                        logger.warning(
                            "job_extraction_failed",
                            page_index=index,
                            error_type=type(error).__name__,
                        )
                    else:
                        outcomes[index] = outcome
                        if outcome.error is not None:
                            logger.warning(
                                "job_extraction_failed",
                                page_index=index,
                                error_type=type(outcome.error).__name__,
                            )
        except BaseException:
            for task in pending:
                task.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            raise

        return [outcome for outcome in outcomes if outcome is not None]
