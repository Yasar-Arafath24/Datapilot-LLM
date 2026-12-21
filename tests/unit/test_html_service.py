from unittest.mock import Mock

import pytest

from datapilot.core.exceptions import (
    ExtractionError,
    ScrapingError,
    ScrapingTimeoutError,
)
from datapilot.scraping.html_parser import (
    BeautifulSoupHTMLParser,
)
from datapilot.scraping.html_service import HTMLExtractionService
from datapilot.scraping.models import ScrapeTarget


@pytest.fixture
def target() -> ScrapeTarget:
    return ScrapeTarget(
        url="https://example.com",
        source_name="Example",
    )


@pytest.fixture
def mock_runner() -> Mock:
    runner = Mock()

    runner.crawl_html.return_value = [
        {
            "source_url": "https://example.com",
            "html": """
                <html>
                    <head>
                        <title>DataPilot AI</title>
                    </head>
                    <body>
                        <main>
                            <h1>Welcome to DataPilot AI</h1>
                            <p>Autonomous web intelligence platform.</p>
                        </main>
                    </body>
                </html>
            """,
        }
    ]

    return runner


def test_html_service_extracts_website_content(
    target: ScrapeTarget,
    mock_runner: Mock,
) -> None:
    service = HTMLExtractionService(runner=mock_runner)

    result = service.extract(target)

    assert result.title == "DataPilot AI"
    assert "Welcome to DataPilot AI" in result.headings
    assert result.paragraphs == ["Autonomous web intelligence platform."]

    mock_runner.crawl_html.assert_called_once_with(target.url)


def test_html_service_rejects_empty_results(
    target: ScrapeTarget,
    mock_runner: Mock,
) -> None:
    mock_runner.crawl_html.return_value = []

    service = HTMLExtractionService(runner=mock_runner)

    with pytest.raises(ScrapingError):
        service.extract(target)


def test_html_service_handles_fetch_failure(
    target: ScrapeTarget,
    mock_runner: Mock,
) -> None:
    mock_runner.crawl_html.side_effect = RuntimeError("Network failure")

    service = HTMLExtractionService(runner=mock_runner)

    with pytest.raises(ScrapingError):
        service.extract(target)


def test_html_service_preserves_scraping_timeout(
    target: ScrapeTarget,
    mock_runner: Mock,
) -> None:
    timeout_error = ScrapingTimeoutError("Worker timed out")
    mock_runner.crawl_html.side_effect = timeout_error

    service = HTMLExtractionService(runner=mock_runner)

    with pytest.raises(ScrapingTimeoutError) as raised:
        service.extract(target)

    assert raised.value is timeout_error


def test_html_service_handles_parsing_failure(
    target: ScrapeTarget,
    mock_runner: Mock,
) -> None:
    mock_parser = Mock(spec=BeautifulSoupHTMLParser)

    mock_parser.parse.side_effect = ValueError("Invalid HTML")

    service = HTMLExtractionService(
        runner=mock_runner,
        parser=mock_parser,
    )

    with pytest.raises(ExtractionError):
        service.extract(target)


def test_html_service_rejects_empty_html(
    target: ScrapeTarget,
    mock_runner: Mock,
) -> None:
    mock_runner.crawl_html.return_value = [
        {
            "source_url": target.url,
            "html": "",
        }
    ]

    service = HTMLExtractionService(runner=mock_runner)

    with pytest.raises(ScrapingError):
        service.extract(target)
