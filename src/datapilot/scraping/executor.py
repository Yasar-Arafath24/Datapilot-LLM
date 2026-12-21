import httpx

from datapilot.core.exceptions import EmptyScrapeContentError, ScrapingError
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.models import ScrapeTarget


class ScrapeExecutor:
    """Execute scraper operations with consistent application rules."""

    def execute(
        self,
        scraper: BaseScraper,
        target: ScrapeTarget,
    ) -> str:
        """Execute a scraper and validate its extracted content."""

        try:
            content = scraper.scrape(target)

        except (TimeoutError, ConnectionError, httpx.HTTPError) as error:
            raise ScrapingError(f"Failed to scrape website: {target.url}") from error

        if not content.strip():
            raise EmptyScrapeContentError(
                f"Scraper returned empty content: {target.url}"
            )

        return content
