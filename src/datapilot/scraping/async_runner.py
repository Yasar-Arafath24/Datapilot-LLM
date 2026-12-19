
import asyncio

from datapilot.core.exceptions import ScrapingError
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.models import ScrapeTarget


async def execute_async_scrape(
    scraper: BaseScraper,
    target: ScrapeTarget,
    semaphore: asyncio.Semaphore,
) -> str:
    """Execute a synchronous scraper with bounded concurrency."""

    async with semaphore:
        try:
            content = await asyncio.to_thread(
                scraper.scrape,
                target,
            )

        except (TimeoutError, ConnectionError) as error:
            raise ScrapingError(
                f"Failed to scrape website: {target.url}"
            ) from error

        if not content.strip():
            raise ScrapingError(
                f"Scraper returned empty content: {target.url}"
            )

        return content


async def execute_multiple_scrapes(
    scraper: BaseScraper,
    targets: list[ScrapeTarget],
    max_concurrency: int = 3,
) -> list[str]:
    """Execute multiple scraping tasks concurrently."""

    if max_concurrency < 1:
        raise ValueError("max_concurrency must be at least 1")

    semaphore = asyncio.Semaphore(max_concurrency)

    tasks = [
        execute_async_scrape(scraper, target, semaphore)
        for target in targets
    ]

    return await asyncio.gather(*tasks)
