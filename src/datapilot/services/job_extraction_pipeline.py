import asyncio
from dataclasses import dataclass
from enum import StrEnum

from datapilot.core.exceptions import EmptyScrapeContentError
from datapilot.discovery.models import DiscoveryResult
from datapilot.discovery.service import URLDiscoveryService
from datapilot.llm.models import JobExtraction, LLMUsage
from datapilot.scraping.extraction_strategy import (
    ExtractionMode,
    HTMLExtractionStrategy,
)
from datapilot.scraping.html_parser import HTMLExtractionResult
from datapilot.scraping.models import ScrapeTarget
from datapilot.services.job_extraction_service import JobExtractionService


class JobPageStatus(StrEnum):
    """Outcome of processing one discovered page through the pipeline."""

    EXTRACTED = "extracted"
    NO_JOB_INFORMATION = "no_job_information"
    EMPTY_CONTENT = "empty_content"
    FAILED = "failed"


@dataclass(frozen=True, slots=True)
class JobPageResult:
    """Validated extraction and source metadata for one discovered page."""

    discovery: DiscoveryResult
    content: HTMLExtractionResult | None
    job: JobExtraction | None
    usage: LLMUsage | None
    error: Exception | None
    status: JobPageStatus

    @property
    def source_url(self) -> str:
        return self.discovery.normalized_url


@dataclass(frozen=True, slots=True)
class _ScrapeOutcome:
    content: HTMLExtractionResult | None = None
    error: Exception | None = None


class JobExtractionPipeline:
    """Coordinate URL discovery, existing page extraction, and LLM validation."""

    def __init__(
        self,
        discovery_service: URLDiscoveryService,
        scraping_strategy: HTMLExtractionStrategy,
        job_extraction_service: JobExtractionService,
        max_scrape_concurrency: int = 3,
    ) -> None:
        if max_scrape_concurrency < 1:
            raise ValueError("max_scrape_concurrency must be at least 1")

        self._discovery_service = discovery_service
        self._scraping_strategy = scraping_strategy
        self._job_extraction_service = job_extraction_service
        self._max_scrape_concurrency = max_scrape_concurrency

    async def run(
        self,
        target: ScrapeTarget,
        objective: str,
        mode: ExtractionMode = ExtractionMode.STATIC,
        wait_for_selector: str | None = None,
    ) -> list[JobPageResult]:
        """Discover, scrape, and extract jobs while isolating page failures."""

        discovered = await self._discovery_service.discover(target, objective)
        if not discovered:
            return []

        # The default Playwright service owns and closes its browser per extraction.
        scrape_concurrency = (
            1 if mode is ExtractionMode.DYNAMIC else self._max_scrape_concurrency
        )
        semaphore = asyncio.Semaphore(scrape_concurrency)

        async def scrape_page(page: DiscoveryResult) -> _ScrapeOutcome:
            page_target = ScrapeTarget(page.normalized_url, target.source_name)
            try:
                async with semaphore:
                    content = await self._scraping_strategy.extract(
                        page_target,
                        mode=mode,
                        wait_for_selector=wait_for_selector,
                    )
            except Exception as error:
                return _ScrapeOutcome(error=error)
            return _ScrapeOutcome(content=content)

        scrape_tasks = [
            asyncio.create_task(
                scrape_page(page),
                name=f"job-page-scrape-{index}",
            )
            for index, page in enumerate(discovered)
        ]
        try:
            scraped_pages = await asyncio.gather(*scrape_tasks)
        except BaseException:
            for task in scrape_tasks:
                if not task.done():
                    task.cancel()
            await asyncio.gather(*scrape_tasks, return_exceptions=True)
            raise

        results: list[JobPageResult | None] = [None] * len(discovered)
        pending_extractions: list[tuple[int, str]] = []

        for index, (page, scraped) in enumerate(
            zip(discovered, scraped_pages, strict=True)
        ):
            if scraped.error is not None:
                results[index] = JobPageResult(
                    discovery=page,
                    content=None,
                    job=None,
                    usage=None,
                    error=scraped.error,
                    status=JobPageStatus.FAILED,
                )
                continue

            content = scraped.content
            if content is None:
                raise RuntimeError("Scrape outcome has neither content nor error.")

            prompt_content = self._content_for_prompt(content)
            if not prompt_content:
                results[index] = JobPageResult(
                    discovery=page,
                    content=content,
                    job=None,
                    usage=None,
                    error=EmptyScrapeContentError(
                        "No readable content was extracted from the discovered page."
                    ),
                    status=JobPageStatus.EMPTY_CONTENT,
                )
                continue

            pending_extractions.append((index, prompt_content))

        extraction_outcomes = await self._job_extraction_service.extract_many(
            [content for _, content in pending_extractions]
        )
        for (index, _), outcome in zip(
            pending_extractions,
            extraction_outcomes,
            strict=True,
        ):
            page = discovered[index]
            content = scraped_pages[index].content
            if outcome.error is not None:
                results[index] = JobPageResult(
                    discovery=page,
                    content=content,
                    job=None,
                    usage=outcome.usage,
                    error=outcome.error,
                    status=JobPageStatus.FAILED,
                )
                continue

            job = outcome.result
            if job is None:
                raise RuntimeError("Successful LLM outcome has no validated job.")

            status = (
                JobPageStatus.EXTRACTED
                if self._has_job_information(job)
                else JobPageStatus.NO_JOB_INFORMATION
            )
            results[index] = JobPageResult(
                discovery=page,
                content=content,
                job=job,
                usage=outcome.usage,
                error=None,
                status=status,
            )

        completed_results = []
        for result in results:
            if result is None:
                raise RuntimeError("Pipeline completed without a result for one page.")
            completed_results.append(result)
        return completed_results

    @staticmethod
    def _content_for_prompt(content: HTMLExtractionResult) -> str:
        sections = []
        if content.title.strip():
            sections.append(f"Page title: {content.title.strip()}")
        if content.description.strip():
            sections.append(f"Page description: {content.description.strip()}")

        body = content.main_content.strip() or content.text.strip()
        if body:
            sections.append(body)

        return "\n\n".join(sections)

    @staticmethod
    def _has_job_information(job: JobExtraction) -> bool:
        return any(
            (
                job.job_title,
                job.company_name,
                job.job_location,
                job.employment_type,
                job.technical_skills,
                job.experience_requirements,
                job.salary_information,
                job.application_url,
            )
        )
