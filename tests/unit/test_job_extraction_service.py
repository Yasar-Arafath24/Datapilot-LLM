import asyncio

import pytest

from datapilot.core.config import settings
from datapilot.core.exceptions import LLMEmptyResponseError, LLMTimeoutError
from datapilot.llm.models import JobExtraction, LLMGenerationResult, LLMUsage
from datapilot.services.job_extraction_service import (
    JobExtractionService,
)

VALID_RESPONSE = """
{
  "job_title": "Python Developer",
  "company_name": "ABC Technologies",
  "job_location": "Chennai, India",
  "employment_type": null,
  "technical_skills": ["Python", "SQL"],
  "experience_requirements": "1-2 years",
  "salary_information": null,
  "application_url": null
}
"""


class StaticProvider:
    def __init__(self, response: str) -> None:
        self.response = response

    async def generate_text(self, prompt: str) -> str:
        return self.response


class TrackingProvider(StaticProvider):
    def __init__(self) -> None:
        super().__init__(VALID_RESPONSE)
        self.active = 0
        self.max_active = 0
        self.call_count = 0

    async def generate_with_usage(self, prompt: str) -> LLMGenerationResult:
        self.call_count += 1
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            await asyncio.sleep(0.01)
            page_number = int(
                prompt.split("<JOB_CONTENT>\n", 1)[1]
                .split("\n</JOB_CONTENT>", 1)[0]
                .removeprefix("page-")
            )
            token_count = page_number + 1
            return LLMGenerationResult(
                text=self.response,
                usage=LLMUsage(
                    prompt_tokens=token_count,
                    response_tokens=0,
                    total_tokens=token_count,
                    model=f"gemini-page-{page_number}",
                    model_role="primary",
                ),
            )
        finally:
            self.active -= 1


class FailingProvider(StaticProvider):
    async def generate_text(self, prompt: str) -> str:
        if "bad page" in prompt:
            raise RuntimeError("simulated provider failure")
        if "timeout page" in prompt:
            raise LLMTimeoutError("simulated timeout")
        return self.response


class GatedProvider(StaticProvider):
    def __init__(self) -> None:
        super().__init__(VALID_RESPONSE)
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.call_count = 0
        self.cancelled_count = 0

    async def generate_text(self, prompt: str) -> str:
        self.call_count += 1
        if self.call_count == 2:
            self.started.set()
        try:
            await self.release.wait()
            return self.response
        finally:
            if not self.release.is_set():
                self.cancelled_count += 1


@pytest.mark.asyncio
async def test_single_job_extraction_returns_validated_model() -> None:
    service = JobExtractionService(StaticProvider(VALID_RESPONSE))

    result = await service.extract("Python Developer at ABC Technologies")

    assert isinstance(result, JobExtraction)
    assert result.job_title == "Python Developer"
    assert result.technical_skills == ["Python", "SQL"]


@pytest.mark.asyncio
async def test_multiple_extractions_respect_configured_concurrency(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "LLM_MAX_CONCURRENCY", 2)
    provider = TrackingProvider()
    service = JobExtractionService(provider)

    outcomes = await service.extract_many([f"page-{index}" for index in range(8)])

    assert len(outcomes) == 8
    assert all(outcome.succeeded for outcome in outcomes)
    assert provider.call_count == 8
    assert provider.max_active == 2
    assert [outcome.usage.prompt_tokens for outcome in outcomes if outcome.usage] == [
        1,
        2,
        3,
        4,
        5,
        6,
        7,
        8,
    ]
    assert all(
        outcome.usage is not None and outcome.usage.response_tokens == 0
        for outcome in outcomes
    )


@pytest.mark.asyncio
async def test_failed_page_does_not_fail_other_extractions() -> None:
    service = JobExtractionService(FailingProvider(VALID_RESPONSE), max_concurrency=2)

    outcomes = await service.extract_many(
        ["good page one", "bad page", "good page two"]
    )

    assert outcomes[0].succeeded
    assert isinstance(outcomes[0].result, JobExtraction)
    assert isinstance(outcomes[1].error, RuntimeError)
    assert outcomes[2].succeeded
    assert isinstance(outcomes[2].result, JobExtraction)


@pytest.mark.asyncio
async def test_timeout_and_empty_response_are_reported_per_page() -> None:
    timeout_service = JobExtractionService(
        FailingProvider(VALID_RESPONSE),
        max_concurrency=2,
    )
    timeout_outcomes = await timeout_service.extract_many(
        ["timeout page", "healthy page"]
    )

    assert isinstance(timeout_outcomes[0].error, LLMTimeoutError)
    assert timeout_outcomes[1].succeeded

    empty_service = JobExtractionService(StaticProvider(""))
    empty_outcomes = await empty_service.extract_many(["empty response page"])

    assert isinstance(empty_outcomes[0].error, LLMEmptyResponseError)


@pytest.mark.asyncio
async def test_cancellation_cancels_and_awaits_running_extractions() -> None:
    provider = GatedProvider()
    service = JobExtractionService(provider, max_concurrency=2)
    batch_task = asyncio.create_task(
        service.extract_many([f"job page {index}" for index in range(10)])
    )

    await asyncio.wait_for(provider.started.wait(), timeout=1)
    assert provider.call_count == 2
    batch_task.cancel()

    with pytest.raises(asyncio.CancelledError):
        await batch_task

    assert provider.cancelled_count == 2


def test_invalid_concurrency_is_rejected() -> None:
    with pytest.raises(ValueError, match="max_concurrency"):
        JobExtractionService(StaticProvider(VALID_RESPONSE), max_concurrency=0)
