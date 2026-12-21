import asyncio
import threading
import time

import pytest

from datapilot.core.exceptions import (
    EmptyScrapeContentError,
    ScrapingTimeoutError,
)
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


class BlockingScraper(BaseScraper):
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()
        self.calls = 0
        self._lock = threading.Lock()

    def scrape(self, target: ScrapeTarget) -> str:
        with self._lock:
            self.calls += 1

        self.started.set()
        self.release.wait(timeout=5)
        return f"Content from {target.url}"


class FailingScraper(BaseScraper):
    def scrape(self, target: ScrapeTarget) -> str:
        raise RuntimeError("scraper failed")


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


@pytest.mark.asyncio
async def test_async_scrape_timeout_is_reported() -> None:
    scraper = BlockingScraper()
    semaphore = asyncio.Semaphore(1)
    target, second_target = create_targets()[:2]

    first_task = asyncio.create_task(
        execute_async_scrape(
            scraper,
            target,
            semaphore,
            timeout=0.02,
        )
    )
    assert await asyncio.to_thread(scraper.started.wait, 2)

    with pytest.raises(ScrapingTimeoutError, match="exceeded"):
        await first_task

    second_task = asyncio.create_task(
        execute_async_scrape(
            scraper,
            second_target,
            semaphore,
            timeout=None,
        )
    )

    try:
        await asyncio.sleep(0.05)
        assert scraper.calls == 1
    finally:
        scraper.release.set()

    assert await second_task == f"Content from {second_target.url}"
    assert scraper.calls == 2


@pytest.mark.asyncio
async def test_cancelled_thread_keeps_its_concurrency_slot_until_finished() -> None:
    scraper = BlockingScraper()
    semaphore = asyncio.Semaphore(1)
    target, second_target = create_targets()[:2]

    first_task = asyncio.create_task(
        execute_async_scrape(
            scraper,
            target,
            semaphore,
            timeout=None,
        )
    )
    assert await asyncio.to_thread(scraper.started.wait, 2)

    first_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first_task

    second_task = asyncio.create_task(
        execute_async_scrape(
            scraper,
            second_target,
            semaphore,
            timeout=None,
        )
    )

    try:
        await asyncio.sleep(0.05)
        assert scraper.calls == 1
    finally:
        scraper.release.set()

    assert await second_task == f"Content from {second_target.url}"
    assert scraper.calls == 2


@pytest.mark.asyncio
async def test_timeout_while_waiting_does_not_start_scraper_later() -> None:
    scraper = BlockingScraper()
    semaphore = asyncio.Semaphore(1)
    target, queued_target = create_targets()[:2]

    active_task = asyncio.create_task(
        execute_async_scrape(
            scraper,
            target,
            semaphore,
            timeout=None,
        )
    )
    assert await asyncio.to_thread(scraper.started.wait, 2)

    with pytest.raises(ScrapingTimeoutError):
        await execute_async_scrape(
            scraper,
            queued_target,
            semaphore,
            timeout=0.02,
        )

    assert scraper.calls == 1
    scraper.release.set()
    assert await active_task == f"Content from {target.url}"
    assert scraper.calls == 1


@pytest.mark.asyncio
async def test_async_scrape_propagates_unexpected_exception() -> None:
    with pytest.raises(RuntimeError, match="scraper failed"):
        await execute_multiple_scrapes(
            FailingScraper(),
            create_targets()[:1],
        )


@pytest.mark.asyncio
async def test_async_scrape_rejects_invalid_timeout() -> None:
    with pytest.raises(ValueError, match="timeout"):
        await execute_multiple_scrapes(
            MockScraper(),
            create_targets()[:1],
            timeout=0,
        )
