from typing import Any

from scrapy import Spider, signals
from scrapy.crawler import CrawlerProcess
from scrapy.http import Response

from datapilot.scraping.scrapy_engine.settings import (
    build_scrapy_settings,
)
from datapilot.scraping.spiders.html_spider import HTMLSpider
from datapilot.scraping.spiders.metadata_spider import MetadataSpider


class ScrapyEngineRunner:
    """Run a single Scrapy crawl and collect extracted items."""

    def __init__(
        self,
        user_agent: str = "DataPilotAI/0.1",
        download_timeout: int = 30,
        download_delay: float = 2.0,
        concurrent_requests: int = 8,
    ) -> None:
        self._settings = build_scrapy_settings(
            user_agent=user_agent,
            download_timeout=download_timeout,
            download_delay=download_delay,
            concurrent_requests=concurrent_requests,
        )

        self._collected_items: list[dict[str, Any]] = []
        self._has_run = False

    def _collect_item(
        self,
        item: Any,
        response: Response,
        spider: Spider,
    ) -> None:
        """Collect an item emitted by a Scrapy spider."""

        self._collected_items.append(dict(item))

    def crawl_metadata(self, start_url: str) -> list[dict[str, Any]]:
        """Execute one metadata crawl."""

        if self._has_run:
            raise RuntimeError(
                "ScrapyEngineRunner is single-use. "
                "Create a persistent crawl manager for repeated crawls."
            )

        self._has_run = True

        process = CrawlerProcess(settings=self._settings)

        crawler = process.create_crawler(MetadataSpider)

        crawler.signals.connect(
            self._collect_item,
            signal=signals.item_scraped,
        )

        process.crawl(crawler, start_url=start_url)
        process.start()

        return list(self._collected_items)

    def crawl_html(self, start_url: str) -> list[dict[str, Any]]:
        """Fetch raw HTML from a website using the HTML spider."""

        if self._has_run:
            raise RuntimeError(
                "ScrapyEngineRunner is single-use. "
                "Create a new runner for another crawl."
            )

        self._has_run = True

        process = CrawlerProcess(settings=self._settings)

        crawler = process.create_crawler(HTMLSpider)

        crawler.signals.connect(
            self._collect_item,
            signal=signals.item_scraped,
        )

        process.crawl(crawler, start_url=start_url)
        process.start()

        return list(self._collected_items)
