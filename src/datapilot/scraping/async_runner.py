import asyncio
import math
from time import perf_counter

from datapilot.core.exceptions import (
    DataPilotError,
    EmptyScrapeContentError,
    ScrapingError,
    ScrapingTimeoutError,
)
from datapilot.core.logging import get_logger
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.executor import ScrapeExecutor
from datapilot.scraping.models import ScrapeTarget

logger = get_logger(__name__)


def _validate_timeout(timeout: float | None) -> None:
    if timeout is not None and (not math.isfinite(timeout) or timeout <= 0):
        raise ValueError("timeout must be a positive finite number or None")


def _consume_background_task(
    task: asyncio.Task[str],
    target: ScrapeTarget,
) -> None:
    try:
        task.result()
    except asyncio.CancelledError:
        logger.info(
            "async_scraping_background_task_cancelled",
            source=target.source_name,
            url=target.url,
        )
    except Exception as error:
        logger.error(
            "async_scraping_background_task_failed",
            source=target.source_name,
            url=target.url,
            error_type=type(error).__name__,
            error=str(error),
        )


async def execute_async_scrape(
    scraper: BaseScraper,
    target: ScrapeTarget,
    semaphore: asyncio.Semaphore,
    executor: ScrapeExecutor | None = None,
    timeout: float | None = 30.0,
) -> str:
    """Run an ordinary synchronous scraper under bounded async concurrency.

    Cancellation and timeout stop awaiting the worker thread, not the thread
    itself. The semaphore remains held until that synchronous operation ends.
    Scrapy crawls use ``ScrapyEngineRunner``'s subprocess boundary instead.
    """

    _validate_timeout(timeout)
    active_executor = executor or ScrapeExecutor()
    start_time = perf_counter()
    outcome = "failed"
    thread_started = asyncio.Event()

    async def execute_in_thread() -> str:
        async with semaphore:
            thread_started.set()
            return await asyncio.to_thread(
                active_executor.execute,
                scraper,
                target,
            )

    def retain_worker_until_completion() -> None:
        if thread_started.is_set():
            worker_task.add_done_callback(
                lambda task: _consume_background_task(task, target)
            )
        else:
            worker_task.cancel()

    worker_task = asyncio.create_task(execute_in_thread())

    logger.info(
        "async_scraping_started",
        source=target.source_name,
        url=target.url,
    )

    try:
        if timeout is None:
            content = await asyncio.shield(worker_task)
        else:
            timeout_scope = asyncio.timeout(timeout)
            try:
                async with timeout_scope:
                    content = await asyncio.shield(worker_task)
            except TimeoutError as error:
                if not timeout_scope.expired():
                    raise

                outcome = "timed_out"
                retain_worker_until_completion()
                logger.error(
                    "async_scraping_timed_out",
                    source=target.source_name,
                    url=target.url,
                    timeout=timeout,
                )
                raise ScrapingTimeoutError(
                    f"Scraping exceeded {timeout} seconds: {target.url}"
                ) from error

        outcome = "completed"
        logger.info(
            "async_scraping_completed",
            source=target.source_name,
            url=target.url,
            content_length=len(content),
        )
        return content
    except asyncio.CancelledError:
        outcome = "cancelled"
        retain_worker_until_completion()
        logger.info(
            "async_scraping_cancelled",
            source=target.source_name,
            url=target.url,
        )
        raise
    except EmptyScrapeContentError:
        logger.exception(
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
    finally:
        duration_ms = round((perf_counter() - start_time) * 1000, 2)
        logger.info(
            "async_scraping_finished",
            source=target.source_name,
            url=target.url,
            duration_ms=duration_ms,
            outcome=outcome,
        )


async def execute_multiple_scrapes(
    scraper: BaseScraper,
    targets: list[ScrapeTarget],
    max_concurrency: int = 3,
    executor: ScrapeExecutor | None = None,
    timeout: float | None = 30.0,
) -> list[str]:
    """Run synchronous scrapers concurrently with a hard bound.

    The shared scraper implementation must be safe for concurrent calls.
    """

    if max_concurrency < 1:
        raise ValueError("max_concurrency must be at least 1")

    _validate_timeout(timeout)
    semaphore = asyncio.Semaphore(max_concurrency)

    tasks = [
        asyncio.create_task(
            execute_async_scrape(
                scraper,
                target,
                semaphore,
                executor,
                timeout,
            )
        )
        for target in targets
    ]

    try:
        return await asyncio.gather(*tasks)
    except BaseException:
        for task in tasks:
            if not task.done():
                task.cancel()

        await asyncio.gather(*tasks, return_exceptions=True)
        raise
