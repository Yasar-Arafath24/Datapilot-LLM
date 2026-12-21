import math

from datapilot.scraping.async_runner import execute_multiple_scrapes
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.executor import ScrapeExecutor
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.runner import execute_scrape


class ScrapingService:
    """Coordinate scraping operations through injected dependencies."""

    def __init__(
        self,
        scraper: BaseScraper,
        executor: ScrapeExecutor | None = None,
        max_concurrency: int = 3,
        scrape_timeout: float | None = 30.0,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")

        if scrape_timeout is not None and (
            not math.isfinite(scrape_timeout) or scrape_timeout <= 0
        ):
            raise ValueError("scrape_timeout must be positive and finite or None")

        self._scraper = scraper
        self._executor = executor or ScrapeExecutor()
        self._max_concurrency = max_concurrency
        self._scrape_timeout = scrape_timeout

    def scrape(self, target: ScrapeTarget) -> str:
        """Execute a single scraping operation."""

        return execute_scrape(
            scraper=self._scraper,
            target=target,
            executor=self._executor,
        )

    async def scrape_many(
        self,
        targets: list[ScrapeTarget],
    ) -> list[str]:
        """Execute multiple scraping operations concurrently."""

        return await execute_multiple_scrapes(
            scraper=self._scraper,
            targets=targets,
            max_concurrency=self._max_concurrency,
            executor=self._executor,
            timeout=self._scrape_timeout,
        )
