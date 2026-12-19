
import pytest

from datapilot.core.exceptions import ScrapingError
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.runner import execute_scrape


class SuccessfulScraper(BaseScraper):

    def scrape(self, target: ScrapeTarget) -> str:
        return "Extracted website content"


class TimeoutScraper(BaseScraper):

    def scrape(self, target: ScrapeTarget) -> str:
        raise TimeoutError("Website request timed out")


class ConnectionFailureScraper(BaseScraper):

    def scrape(self, target: ScrapeTarget) -> str:
        raise ConnectionError("Unable to connect")


class EmptyContentScraper(BaseScraper):

    def scrape(self, target: ScrapeTarget) -> str:
        return "   "


class ApplicationErrorScraper(BaseScraper):

    def scrape(self, target: ScrapeTarget) -> str:
        raise ScrapingError("Original application error")


def create_target() -> ScrapeTarget:
    return ScrapeTarget(
        "https://example.com",
        "Example Website",
    )


def test_successful_scraping():
    result = execute_scrape(
        SuccessfulScraper(),
        create_target(),
    )

    assert result == "Extracted website content"


def test_timeout_is_converted_to_scraping_error():
    with pytest.raises(ScrapingError) as error:
        execute_scrape(TimeoutScraper(), create_target())

    assert isinstance(error.value.__cause__, TimeoutError)


def test_connection_error_is_converted_to_scraping_error():
    with pytest.raises(ScrapingError) as error:
        execute_scrape(ConnectionFailureScraper(), create_target())

    assert isinstance(error.value.__cause__, ConnectionError)


def test_empty_content_is_rejected():
    with pytest.raises(ScrapingError, match="empty content"):
        execute_scrape(EmptyContentScraper(), create_target())


def test_existing_application_error_is_preserved():
    with pytest.raises(
        ScrapingError,
        match="Original application error",
    ):
        execute_scrape(ApplicationErrorScraper(), create_target())
