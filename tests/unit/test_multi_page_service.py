from unittest.mock import MagicMock

import pytest

from datapilot.core.exceptions import (
    ExtractionError,
    ScrapingError,
    ScrapingTimeoutError,
)
from datapilot.scraping.html_parser import BeautifulSoupHTMLParser
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.multi_page_service import (
    MultiPageHTMLExtractionService,
)


@pytest.fixture
def target() -> ScrapeTarget:
    return ScrapeTarget(
        url="https://example.com",
        source_name="Example",
    )


@pytest.fixture
def runner() -> MagicMock:
    return MagicMock()


@pytest.fixture
def parser() -> BeautifulSoupHTMLParser:
    return BeautifulSoupHTMLParser()


def test_multi_page_service_extracts_multiple_pages(
    target: ScrapeTarget,
    runner: MagicMock,
    parser: BeautifulSoupHTMLParser,
) -> None:
    """Verify that multiple crawled pages are parsed correctly."""

    runner.crawl_website.return_value = [
        {
            "source_url": "https://example.com",
            "html": "<html><title>Home</title><h1>Home Page</h1></html>",
            "depth": 0,
        },
        {
            "source_url": "https://example.com/about",
            "html": "<html><title>About</title><h1>About Page</h1></html>",
            "depth": 1,
        },
    ]

    service = MultiPageHTMLExtractionService(
        runner=runner,
        parser=parser,
    )

    results = service.extract(
        target,
        max_depth=2,
        max_pages=5,
    )

    assert len(results) == 2

    assert results[0].source_url == "https://example.com"
    assert results[0].depth == 0
    assert results[0].content.title == "Home"
    assert results[0].content.headings == ["Home Page"]

    assert results[1].source_url == "https://example.com/about"
    assert results[1].depth == 1
    assert results[1].content.title == "About"
    assert results[1].content.headings == ["About Page"]

    runner.crawl_website.assert_called_once_with(
        start_url=target.url,
        max_depth=2,
        max_pages=5,
    )


def test_multi_page_service_rejects_empty_crawl_results(
    target: ScrapeTarget,
    runner: MagicMock,
) -> None:
    """Verify that an empty crawl result raises a scraping error."""

    runner.crawl_website.return_value = []

    service = MultiPageHTMLExtractionService(runner=runner)

    with pytest.raises(ScrapingError, match="No pages were collected"):
        service.extract(target)


def test_multi_page_service_wraps_crawl_errors(
    target: ScrapeTarget,
    runner: MagicMock,
) -> None:
    """Verify that crawler failures are wrapped consistently."""

    runner.crawl_website.side_effect = RuntimeError("Crawler failure")

    service = MultiPageHTMLExtractionService(runner=runner)

    with pytest.raises(ScrapingError, match="Failed to crawl website"):
        service.extract(target)


def test_multi_page_service_preserves_scraping_timeout(
    target: ScrapeTarget,
    runner: MagicMock,
) -> None:
    timeout_error = ScrapingTimeoutError("Worker timed out")
    runner.crawl_website.side_effect = timeout_error

    service = MultiPageHTMLExtractionService(runner=runner)

    with pytest.raises(ScrapingTimeoutError) as raised:
        service.extract(target)

    assert raised.value is timeout_error


@pytest.mark.parametrize(
    ("max_depth", "max_pages", "message"),
    [
        (-1, 10, "Maximum depth cannot be negative"),
        (2, 0, "Maximum pages must be at least 1"),
    ],
)
def test_multi_page_service_rejects_invalid_limits(
    target: ScrapeTarget,
    runner: MagicMock,
    max_depth: int,
    max_pages: int,
    message: str,
) -> None:
    service = MultiPageHTMLExtractionService(runner=runner)

    with pytest.raises(ValueError, match=message):
        service.extract(
            target,
            max_depth=max_depth,
            max_pages=max_pages,
        )

    runner.crawl_website.assert_not_called()


def test_multi_page_service_rejects_empty_html(
    target: ScrapeTarget,
    runner: MagicMock,
) -> None:
    """Verify that empty HTML is rejected."""

    runner.crawl_website.return_value = [
        {
            "source_url": "https://example.com",
            "html": "",
            "depth": 0,
        }
    ]

    service = MultiPageHTMLExtractionService(runner=runner)

    with pytest.raises(ScrapingError, match="Empty HTML"):
        service.extract(target)


def test_multi_page_service_rejects_missing_source_url(
    target: ScrapeTarget,
    runner: MagicMock,
) -> None:
    """Verify that pages without a source URL are rejected."""

    runner.crawl_website.return_value = [
        {
            "html": "<html><h1>Example</h1></html>",
            "depth": 0,
        }
    ]

    service = MultiPageHTMLExtractionService(runner=runner)

    with pytest.raises(ScrapingError, match="missing its source URL"):
        service.extract(target)


def test_multi_page_service_rejects_invalid_depth(
    target: ScrapeTarget,
    runner: MagicMock,
) -> None:
    """Verify that invalid crawl depth metadata is rejected."""

    runner.crawl_website.return_value = [
        {
            "source_url": "https://example.com",
            "html": "<html><h1>Example</h1></html>",
            "depth": -1,
        }
    ]

    service = MultiPageHTMLExtractionService(runner=runner)

    with pytest.raises(ScrapingError, match="Invalid crawl depth"):
        service.extract(target)


def test_multi_page_service_wraps_parser_errors(
    target: ScrapeTarget,
    runner: MagicMock,
) -> None:
    """Verify that HTML parser failures are wrapped as extraction errors."""

    runner.crawl_website.return_value = [
        {
            "source_url": "https://example.com",
            "html": "<html><h1>Example</h1></html>",
            "depth": 0,
        }
    ]

    parser = MagicMock()
    parser.parse.side_effect = ValueError("Parsing failure")

    service = MultiPageHTMLExtractionService(
        runner=runner,
        parser=parser,
    )

    with pytest.raises(ExtractionError, match="Failed to parse crawled page"):
        service.extract(target)
