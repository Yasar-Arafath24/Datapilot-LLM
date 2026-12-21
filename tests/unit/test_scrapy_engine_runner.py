from unittest.mock import Mock

import pytest
from scrapy import Spider
from scrapy.http import HtmlResponse, Request
from scrapy.settings import Settings

from datapilot.scraping.scrapy_engine.runner import ScrapyEngineRunner
from datapilot.scraping.spiders.multi_page_spider import MultiPageHTMLSpider


def test_engine_runner_initializes() -> None:
    runner = ScrapyEngineRunner()

    assert runner._settings.get("BOT_NAME") == "datapilot"
    assert runner._settings.getbool("ROBOTSTXT_OBEY") is True


def test_engine_runner_accepts_custom_settings() -> None:
    runner = ScrapyEngineRunner(
        user_agent="DataPilotAI/Test",
        download_timeout=45,
        download_delay=1.5,
        concurrent_requests=4,
    )

    assert runner._settings.get("USER_AGENT") == "DataPilotAI/Test"
    assert runner._settings.getint("DOWNLOAD_TIMEOUT") == 45
    assert runner._settings.getfloat("DOWNLOAD_DELAY") == 1.5
    assert runner._settings.getint("CONCURRENT_REQUESTS") == 4


def test_engine_runner_collects_scraped_items() -> None:
    runner = ScrapyEngineRunner()

    response = HtmlResponse(
        url="https://example.com",
        request=Request(url="https://example.com"),
        body=b"<html><title>Example</title></html>",
        encoding="utf-8",
    )

    spider = Spider(name="test_spider")

    runner._collect_item(
        {"title": "Example", "url": "https://example.com"},
        response,
        spider,
    )

    assert runner._collected_items == [
        {"title": "Example", "url": "https://example.com"}
    ]


def test_engine_runner_rejects_repeated_execution() -> None:
    runner = ScrapyEngineRunner()
    runner._has_run = True

    with pytest.raises(RuntimeError, match="single-use"):
        runner.crawl_metadata("https://example.com")


def test_engine_runner_crawls_website_with_limits(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    process = Mock()
    captured_settings: Settings | None = None

    def create_process(settings: Settings) -> Mock:
        nonlocal captured_settings
        captured_settings = settings
        return process

    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.CrawlerProcess",
        create_process,
    )

    runner = ScrapyEngineRunner()

    assert (
        runner.crawl_website(
            "https://example.com",
            max_depth=3,
            max_pages=5,
        )
        == []
    )

    assert captured_settings is not None
    assert captured_settings.getint("DEPTH_LIMIT") == 3
    assert captured_settings.getint("CLOSESPIDER_PAGECOUNT") == 6
    process.create_crawler.assert_called_once_with(MultiPageHTMLSpider)
    process.crawl.assert_called_once_with(
        process.create_crawler.return_value,
        start_url="https://example.com",
        max_depth=3,
        max_pages=5,
    )
    process.start.assert_called_once_with()


@pytest.mark.parametrize(
    ("max_depth", "max_pages", "message"),
    [
        (-1, 10, "Maximum depth cannot be negative"),
        (2, 0, "Maximum pages must be at least 1"),
    ],
)
def test_engine_runner_rejects_invalid_website_limits(
    max_depth: int,
    max_pages: int,
    message: str,
) -> None:
    runner = ScrapyEngineRunner()

    with pytest.raises(ValueError, match=message):
        runner.crawl_website(
            "https://example.com",
            max_depth=max_depth,
            max_pages=max_pages,
        )
