import asyncio
from time import perf_counter

from datapilot.core.exceptions import (
    DataPilotError,
    EmptyScrapeContentError,
    ScrapingError,
)
from datapilot.core.logging import get_logger
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.executor import ScrapeExecutor
from datapilot.scraping.models import ScrapeTarget

logger = get_logger(__name__)


async def execute_async_scrape(
    scraper: BaseScraper,
    target: ScrapeTarget,
    semaphore: asyncio.Semaphore,
    executor: ScrapeExecutor | None = None,
) -> str:
    """Execute a synchronous scraper with bounded concurrency."""

    active_executor = executor or ScrapeExecutor()

    async with semaphore:
        start_time = perf_counter()

        logger.info(
            "async_scraping_started",
            source=target.source_name,
            url=target.url,
        )

        try:
            content = await asyncio.to_thread(
                active_executor.execute,
                scraper,
                target,
            )

        except EmptyScrapeContentError:
            logger.error(
                "async_scraping_empty_content",
                source=target.source_name,
                url=target.url,
            )
            raise

        except ScrapingError:
            logger.exception(
                "async_scraping_failed",
                source=target.source_name,
                url=target.url,
            )
            raise

        except DataPilotError:
            logger.exception(
                "async_scraping_application_error",
                source=target.source_name,
                url=target.url,
            )
            raise

        except Exception:
            logger.exception(
                "async_scraping_unexpected_error",
                source=target.source_name,
                url=target.url,
            )
            raise

        duration_ms = round(
            (perf_counter() - start_time) * 1000,
            2,
        )

        logger.info(
            "async_scraping_completed",
            source=target.source_name,
            url=target.url,
            content_length=len(content),
            duration_ms=duration_ms,
        )

        return content


async def execute_multiple_scrapes(
    scraper: BaseScraper,
    targets: list[ScrapeTarget],
    max_concurrency: int = 3,
    executor: ScrapeExecutor | None = None,
) -> list[str]:
    """Execute multiple scraping tasks concurrently."""

    if max_concurrency < 1:
        raise ValueError("max_concurrency must be at least 1")

    semaphore = asyncio.Semaphore(max_concurrency)

    tasks = [
        execute_async_scrape(scraper, target, semaphore, executor) for target in targets
    ]

    return await asyncio.gather(*tasks)
