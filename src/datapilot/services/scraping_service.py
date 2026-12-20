from datapilot.scraping.async_runner import execute_multiple_scrapes
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.runner import execute_scrape


class ScrapingService:
    """Coordinate scraping operations using an injected scraper."""

    def __init__(
        self,
        scraper: BaseScraper,
        max_concurrency: int = 3,
    ) -> None:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be at least 1")

        self._scraper = scraper
        self._max_concurrency = max_concurrency

    def scrape(self, target: ScrapeTarget) -> str:
        """Execute a single scraping operation."""

        return execute_scrape(self._scraper, target)

    async def scrape_many(
        self,
        targets: list[ScrapeTarget],
    ) -> list[str]:
        """Execute multiple scraping operations concurrently."""

        return await execute_multiple_scrapes(
            scraper=self._scraper,
            targets=targets,
            max_concurrency=self._max_concurrency,
        )
