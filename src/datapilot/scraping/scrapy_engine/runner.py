from typing import Any

from scrapy import Spider, signals
from scrapy.crawler import CrawlerProcess
from scrapy.http import Response

from datapilot.scraping.scrapy_engine.settings import (
    build_scrapy_settings,
)
from datapilot.scraping.spiders.html_spider import HTMLSpider
from datapilot.scraping.spiders.metadata_spider import MetadataSpider
from datapilot.scraping.spiders.multi_page_spider import (
    MultiPageHTMLSpider,
)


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

    def crawl_website(
        self,
        start_url: str,
        max_depth: int = 2,
        max_pages: int = 10,
    ) -> list[dict[str, Any]]:
        """Crawl multiple internal pages within configured limits."""

        if self._has_run:
            raise RuntimeError(
                "ScrapyEngineRunner is single-use. "
                "Create a new runner for another crawl."
            )

        if max_depth < 0:
            raise ValueError("Maximum depth cannot be negative")

        if max_pages < 1:
            raise ValueError("Maximum pages must be at least 1")

        self._has_run = True

        crawl_settings = self._settings.copy()

        crawl_settings.set("DEPTH_LIMIT", max_depth)
        # Scrapy also counts its robots.txt response toward this limit.
        crawl_settings.set("CLOSESPIDER_PAGECOUNT", max_pages + 1)

        process = CrawlerProcess(settings=crawl_settings)

        crawler = process.create_crawler(MultiPageHTMLSpider)

        crawler.signals.connect(
            self._collect_item,
            signal=signals.item_scraped,
        )

        process.crawl(
            crawler,
            start_url=start_url,
            max_depth=max_depth,
            max_pages=max_pages,
        )

        process.start()

        return list(self._collected_items)
