import pytest
from scrapy import Spider
from scrapy.http import HtmlResponse, Request

from datapilot.scraping.scrapy_engine.runner import ScrapyEngineRunner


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
