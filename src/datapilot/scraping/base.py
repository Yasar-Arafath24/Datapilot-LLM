from abc import ABC, abstractmethod

from datapilot.scraping.models import ScrapeTarget


class BaseScraper(ABC):
    """Interface for synchronous scrapers used by the async thread runner.

    Implementations shared across concurrent calls must be thread-safe.
    Reactor-based Scrapy crawls use ``ScrapyEngineRunner`` instead.
    """

    @abstractmethod
    def scrape(self, target: ScrapeTarget) -> str:
        """Scrape a target and return its extracted content."""
        raise NotImplementedError
