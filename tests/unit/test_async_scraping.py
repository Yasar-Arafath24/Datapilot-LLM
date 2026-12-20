import asyncio
import time

import pytest

from datapilot.core.exceptions import EmptyScrapeContentError
from datapilot.scraping.async_runner import (
    execute_async_scrape,
    execute_multiple_scrapes,
)
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.models import ScrapeTarget


class MockScraper(BaseScraper):
    def scrape(self, target: ScrapeTarget) -> str:
        time.sleep(0.2)
        return f"Content from {target.url}"


class EmptyScraper(BaseScraper):
    def scrape(self, target: ScrapeTarget) -> str:
        return ""


def create_targets() -> list[ScrapeTarget]:
    return [
        ScrapeTarget("https://example.com", "Example"),
        ScrapeTarget("https://python.org", "Python"),
        ScrapeTarget("https://github.com", "GitHub"),
    ]


@pytest.mark.asyncio
async def test_multiple_scrapes_return_results():
    results = await execute_multiple_scrapes(
        MockScraper(),
        create_targets(),
        max_concurrency=3,
    )

    assert len(results) == 3
    assert "https://example.com" in results[0]


@pytest.mark.asyncio
async def test_concurrent_scraping():
    start = time.perf_counter()

    await execute_multiple_scrapes(
        MockScraper(),
        create_targets(),
        max_concurrency=3,
    )

    elapsed = time.perf_counter() - start

    assert elapsed < 0.55


@pytest.mark.asyncio
async def test_semaphore_limits_concurrency():
    scraper = MockScraper()
    targets = create_targets()

    start = time.perf_counter()

    await execute_multiple_scrapes(
        scraper,
        targets,
        max_concurrency=1,
    )

    elapsed = time.perf_counter() - start

    assert elapsed >= 0.55


@pytest.mark.asyncio
async def test_empty_content_raises_scraping_error():
    semaphore = asyncio.Semaphore(1)

    with pytest.raises(EmptyScrapeContentError, match="empty content"):
        await execute_async_scrape(
            EmptyScraper(),
            create_targets()[0],
            semaphore,
        )


@pytest.mark.asyncio
async def test_invalid_concurrency_is_rejected():
    with pytest.raises(ValueError):
        await execute_multiple_scrapes(
            MockScraper(),
            create_targets(),
            max_concurrency=0,
        )
