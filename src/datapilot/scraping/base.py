from abc import ABC, abstractmethod

from datapilot.scraping.models import ScrapeTarget


class BaseScraper(ABC):
    """Common interface for all DataPilot scraping engines."""

    @abstractmethod
    def scrape(self, target: ScrapeTarget) -> str:
        """Scrape a target and return its extracted content."""
        raise NotImplementedError
