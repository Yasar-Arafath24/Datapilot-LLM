import httpx
import pytest

from datapilot.core.exceptions import (
    EmptyScrapeContentError,
    ScrapingError,
)
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.executor import ScrapeExecutor
from datapilot.scraping.models import ScrapeTarget


class SuccessfulScraper(BaseScraper):
    def scrape(self, target: ScrapeTarget) -> str:
        return "Extracted content"


class TimeoutScraper(BaseScraper):
    def scrape(self, target: ScrapeTarget) -> str:
        raise TimeoutError("Request timed out")


class EmptyScraper(BaseScraper):
    def scrape(self, target: ScrapeTarget) -> str:
        return " "


class HttpxFailureScraper(BaseScraper):
    def __init__(self, error: httpx.HTTPError) -> None:
        self.error = error

    def scrape(self, target: ScrapeTarget) -> str:
        raise self.error


def create_target() -> ScrapeTarget:
    return ScrapeTarget(
        "https://example.com",
        "Example",
    )


def test_executor_returns_valid_content() -> None:
    executor = ScrapeExecutor()

    result = executor.execute(
        SuccessfulScraper(),
        create_target(),
    )

    assert result == "Extracted content"


def test_executor_converts_timeout_error() -> None:
    executor = ScrapeExecutor()

    with pytest.raises(ScrapingError) as error:
        executor.execute(
            TimeoutScraper(),
            create_target(),
        )

    assert isinstance(error.value.__cause__, TimeoutError)


def test_executor_rejects_empty_content() -> None:
    executor = ScrapeExecutor()

    with pytest.raises(EmptyScrapeContentError, match="empty content"):
        executor.execute(
            EmptyScraper(),
            create_target(),
        )


@pytest.mark.parametrize(
    "error",
    [
        httpx.ConnectError(
            "connection failed",
            request=httpx.Request("GET", "https://example.com"),
        ),
        httpx.ReadTimeout(
            "request timed out",
            request=httpx.Request("GET", "https://example.com"),
        ),
        httpx.HTTPStatusError(
            "unexpected status",
            request=httpx.Request("GET", "https://example.com"),
            response=httpx.Response(503),
        ),
    ],
)
def test_executor_wraps_httpx_failures_with_cause(
    error: httpx.HTTPError,
) -> None:
    with pytest.raises(ScrapingError) as raised:
        ScrapeExecutor().execute(
            HttpxFailureScraper(error),
            create_target(),
        )

    assert raised.value.__cause__ is error
