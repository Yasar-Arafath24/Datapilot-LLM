import asyncio

import pytest

from datapilot.core.exceptions import EmptyScrapeContentError, LLMInvalidJSONError
from datapilot.discovery.models import DiscoveryMethod, DiscoveryResult
from datapilot.llm.models import LLMGenerationResult, LLMUsage
from datapilot.scraping.extraction_strategy import (
    ExtractionMode,
    HTMLExtractionStrategy,
)
from datapilot.scraping.html_parser import HTMLExtractionResult
from datapilot.scraping.models import ScrapeTarget
from datapilot.services.job_extraction_pipeline import (
    JobExtractionPipeline,
    JobPageStatus,
)
from datapilot.services.job_extraction_service import JobExtractionService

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

NO_JOB_RESPONSE = """
{
  "job_title": null,
  "company_name": null,
  "job_location": null,
  "employment_type": null,
  "technical_skills": null,
  "experience_requirements": null,
  "salary_information": null,
  "application_url": null
}
"""


def discovery_result(url: str, *, relevance_score: float = 80) -> DiscoveryResult:
    return DiscoveryResult(
        original_url=url,
        normalized_url=url,
        source_url="https://example.com/",
        discovery_method=DiscoveryMethod.HTML_ANCHOR,
        anchor_text="Open job",
        page_title="Discovered listing",
        relevance_score=relevance_score,
        discovery_depth=1,
    )


def html_result(
    text: str,
    *,
    title: str = "Python Developer",
    description: str = "A software engineering role",
) -> HTMLExtractionResult:
    return HTMLExtractionResult(
        title=title,
        description=description,
        headings=[],
        paragraphs=[],
        links=[],
        images=[],
        tables=[],
        lists=[],
        main_content=text,
        text=text,
    )


class FakeDiscoveryService:
    def __init__(self, pages: list[DiscoveryResult]) -> None:
        self.pages = pages
        self.call: tuple[ScrapeTarget, str] | None = None

    async def discover(
        self,
        target: ScrapeTarget,
        objective: str,
    ) -> list[DiscoveryResult]:
        self.call = (target, objective)
        return self.pages


class FakeScrapingStrategy:
    def __init__(
        self,
        contents: dict[str, HTMLExtractionResult | Exception],
        delay: float = 0,
    ) -> None:
        self.contents = contents
        self.delay = delay
        self.active = 0
        self.max_active = 0
        self.calls: list[tuple[ScrapeTarget, ExtractionMode, str | None]] = []

    async def extract(
        self,
        target: ScrapeTarget,
        mode: ExtractionMode = ExtractionMode.STATIC,
        wait_for_selector: str | None = None,
    ) -> HTMLExtractionResult:
        self.calls.append((target, mode, wait_for_selector))
        self.active += 1
        self.max_active = max(self.max_active, self.active)
        try:
            if self.delay:
                await asyncio.sleep(self.delay)
            content = self.contents[target.url]
            if isinstance(content, Exception):
                raise content
            return content
        finally:
            self.active -= 1


class ContentAwareProvider:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    async def generate_text(self, prompt: str) -> str:
        return (await self.generate_with_usage(prompt)).text

    async def generate_with_usage(self, prompt: str) -> LLMGenerationResult:
        self.prompts.append(prompt)
        if "provider-failure-body" in prompt:
            raise RuntimeError("Simulated provider failure.")
        if "invalid-json-body" in prompt:
            response = "{invalid"
        elif "no-job-body" in prompt:
            response = NO_JOB_RESPONSE
        else:
            response = VALID_RESPONSE

        return LLMGenerationResult(
            text=response,
            usage=LLMUsage(
                prompt_tokens=12,
                response_tokens=24,
                total_tokens=36,
                model="test-model",
                model_role="primary",
            ),
        )


def create_pipeline(
    pages: list[DiscoveryResult],
    contents: dict[str, HTMLExtractionResult | Exception],
    provider: ContentAwareProvider | None = None,
    *,
    max_scrape_concurrency: int = 3,
    delay: float = 0,
) -> tuple[
    JobExtractionPipeline,
    FakeDiscoveryService,
    FakeScrapingStrategy,
    ContentAwareProvider,
]:
    active_provider = provider or ContentAwareProvider()
    discovery = FakeDiscoveryService(pages)
    scraping = FakeScrapingStrategy(contents, delay=delay)
    pipeline = JobExtractionPipeline(
        discovery,
        scraping,
        JobExtractionService(active_provider, max_concurrency=2),
        max_scrape_concurrency=max_scrape_concurrency,
    )
    return pipeline, discovery, scraping, active_provider


@pytest.mark.asyncio
async def test_pipeline_discovers_scrapes_builds_prompt_and_validates_result() -> None:
    target = ScrapeTarget("https://example.com/jobs", "Example")
    page = discovery_result("https://example.com/jobs/python")
    pipeline, discovery, scraping, provider = create_pipeline(
        [page],
        {page.normalized_url: html_result("Python Developer at ABC Technologies")},
    )

    results = await pipeline.run(target, "Find current job listings")

    assert discovery.call == (target, "Find current job listings")
    assert scraping.calls[0][0].url == page.normalized_url
    assert scraping.calls[0][0].source_name == "Example"
    assert results[0].source_url == page.normalized_url
    assert results[0].discovery.relevance_score == 80
    assert results[0].content is not None
    assert results[0].content.title == "Python Developer"
    assert results[0].job is not None
    assert results[0].job.job_title == "Python Developer"
    assert results[0].usage is not None
    assert results[0].usage.model == "test-model"
    assert results[0].status is JobPageStatus.EXTRACTED
    assert "Python Developer at ABC Technologies" in provider.prompts[0]


@pytest.mark.asyncio
async def test_empty_content_and_scrape_failure_do_not_stop_other_pages() -> None:
    target = ScrapeTarget("https://example.com/jobs", "Example")
    empty_page = discovery_result("https://example.com/jobs/empty")
    failed_page = discovery_result("https://example.com/jobs/failing")
    valid_page = discovery_result("https://example.com/jobs/python")
    pipeline, _, _, provider = create_pipeline(
        [empty_page, failed_page, valid_page],
        {
            empty_page.normalized_url: html_result("", title="", description=""),
            failed_page.normalized_url: RuntimeError("Simulated scrape failure."),
            valid_page.normalized_url: html_result("Python Developer"),
        },
    )

    results = await pipeline.run(target, "Find job listings")

    assert [result.status for result in results] == [
        JobPageStatus.EMPTY_CONTENT,
        JobPageStatus.FAILED,
        JobPageStatus.EXTRACTED,
    ]
    assert results[0].content is not None
    assert isinstance(results[0].error, EmptyScrapeContentError)
    assert isinstance(results[1].error, RuntimeError)
    assert results[2].job is not None
    assert len(provider.prompts) == 1


@pytest.mark.asyncio
async def test_provider_and_invalid_json_failures_are_page_scoped() -> None:
    target = ScrapeTarget("https://example.com/jobs", "Example")
    bodies = [
        "healthy job listing",
        "provider-failure-body",
        "invalid-json-body",
    ]
    pages = [
        discovery_result(f"https://example.com/jobs/{index}")
        for index in range(len(bodies))
    ]
    pipeline, _, _, _ = create_pipeline(
        pages,
        {
            page.normalized_url: html_result(body)
            for page, body in zip(pages, bodies, strict=True)
        },
    )

    results = await pipeline.run(target, "Find job listings")

    assert results[0].status is JobPageStatus.EXTRACTED
    assert results[1].status is JobPageStatus.FAILED
    assert isinstance(results[1].error, RuntimeError)
    assert results[2].status is JobPageStatus.FAILED
    assert isinstance(results[2].error, LLMInvalidJSONError)


@pytest.mark.asyncio
async def test_no_job_information_is_distinguished_from_a_failed_extraction() -> None:
    target = ScrapeTarget("https://example.com/jobs", "Example")
    page = discovery_result("https://example.com/jobs/about")
    pipeline, _, _, _ = create_pipeline(
        [page],
        {page.normalized_url: html_result("Company information only: no-job-body")},
    )

    results = await pipeline.run(target, "Find job listings")

    assert results[0].status is JobPageStatus.NO_JOB_INFORMATION
    assert results[0].job is not None
    assert results[0].job.job_title is None
    assert results[0].error is None


@pytest.mark.asyncio
async def test_scraping_concurrency_is_limited() -> None:
    target = ScrapeTarget("https://example.com/jobs", "Example")
    pages = [
        discovery_result(f"https://example.com/jobs/{index}") for index in range(6)
    ]
    pipeline, _, scraping, _ = create_pipeline(
        pages,
        {
            page.normalized_url: html_result(f"Job listing {index}")
            for index, page in enumerate(pages)
        },
        max_scrape_concurrency=2,
        delay=0.005,
    )

    results = await pipeline.run(target, "Find job listings")

    assert len(results) == 6
    assert scraping.max_active == 2


@pytest.mark.asyncio
async def test_dynamic_page_scraping_is_serialized() -> None:
    target = ScrapeTarget("https://example.com/jobs", "Example")
    pages = [
        discovery_result(f"https://example.com/jobs/{index}") for index in range(3)
    ]
    pipeline, _, scraping, _ = create_pipeline(
        pages,
        {
            page.normalized_url: html_result(f"Job listing {index}")
            for index, page in enumerate(pages)
        },
        max_scrape_concurrency=3,
        delay=0.005,
    )

    await pipeline.run(
        target,
        "Find job listings",
        mode=ExtractionMode.DYNAMIC,
    )

    assert scraping.max_active == 1


@pytest.mark.asyncio
async def test_static_pipeline_creates_a_fresh_runner_for_each_page(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class FakeRunner:
        def crawl_html(self, url: str) -> list[dict[str, str]]:
            return [
                {
                    "source_url": url,
                    "html": (
                        "<html><title>Python Developer</title><body>"
                        "<main>Python Developer at ABC Technologies, remote role "
                        "with Python and SQL experience required.</main>"
                        "</body></html>"
                    ),
                }
            ]

    runners: list[FakeRunner] = []

    def create_runner() -> FakeRunner:
        runner = FakeRunner()
        runners.append(runner)
        return runner

    monkeypatch.setattr(
        "datapilot.scraping.html_service.ScrapyEngineRunner",
        create_runner,
    )
    target = ScrapeTarget("https://example.com/jobs", "Example")
    pages = [
        discovery_result("https://example.com/jobs/python"),
        discovery_result("https://example.com/jobs/data"),
    ]
    provider = ContentAwareProvider()
    pipeline = JobExtractionPipeline(
        FakeDiscoveryService(pages),
        HTMLExtractionStrategy(),
        JobExtractionService(provider, max_concurrency=2),
    )

    results = await pipeline.run(target, "Find job listings")

    assert len(runners) == 2
    assert all(result.status is JobPageStatus.EXTRACTED for result in results)
    assert len(provider.prompts) == 2


def test_pipeline_rejects_nonpositive_scrape_concurrency() -> None:
    with pytest.raises(ValueError, match="max_scrape_concurrency"):
        create_pipeline(
            [],
            {},
            max_scrape_concurrency=0,
        )
