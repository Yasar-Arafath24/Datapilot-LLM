from typing import Literal, Protocol, TypedDict

from datapilot.scraping.models import ScrapeTarget

# Restrict scraping status to two valid values.
ScrapeStatus = Literal["success", "failed"]


# Define the structure of a scraped record.
class ScrapeRecord(TypedDict):
    source_url: str
    source_name: str
    content: str
    status: ScrapeStatus


# Define the expected behavior of a scraper.
class ScraperProtocol(Protocol):
    def scrape(self, target: ScrapeTarget) -> str: ...
