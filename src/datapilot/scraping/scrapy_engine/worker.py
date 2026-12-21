import json
import sys
import traceback
from typing import Any

from scrapy import Spider, signals
from scrapy.crawler import CrawlerProcess
from scrapy.http import Response
from scrapy.settings import Settings

from datapilot.scraping.scrapy_engine.settings import build_scrapy_settings
from datapilot.scraping.scrapy_engine.worker_middleware import (
    WorkerFailureRecorder,
)
from datapilot.scraping.scrapy_engine.worker_protocol import RESULT_PREFIX
from datapilot.scraping.spiders.html_spider import HTMLSpider
from datapilot.scraping.spiders.metadata_spider import MetadataSpider
from datapilot.scraping.spiders.multi_page_spider import MultiPageHTMLSpider


def _run_crawl(payload: dict[str, Any]) -> list[dict[str, Any]]:
    operation = payload.get("operation")
    start_url = payload.get("start_url")
    settings_options = payload.get("settings")

    if not isinstance(start_url, str):
        raise ValueError("Scrapy worker requires a string start URL")

    if not isinstance(settings_options, dict):
        raise ValueError("Scrapy worker requires settings options")

    spiders: dict[str, type[Spider]] = {
        "metadata": MetadataSpider,
        "html": HTMLSpider,
        "website": MultiPageHTMLSpider,
    }

    if not isinstance(operation, str) or operation not in spiders:
        raise ValueError(f"Unsupported Scrapy operation: {operation!r}")

    settings: Settings = build_scrapy_settings(**settings_options)
    settings.set(
        "DOWNLOADER_MIDDLEWARES",
        {
            "datapilot.scraping.scrapy_engine.worker_middleware."
            "WorkerFailureRecorder": 100,
        },
    )
    spider_arguments: dict[str, Any] = {"start_url": start_url}

    if operation == "website":
        max_depth = payload.get("max_depth")
        max_pages = payload.get("max_pages")

        if not isinstance(max_depth, int) or not isinstance(max_pages, int):
            raise ValueError("Website crawl requires integer depth and page limits")

        settings.set("DEPTH_LIMIT", max_depth)
        settings.set("CLOSESPIDER_PAGECOUNT", max_pages + 1)
        spider_arguments.update(
            max_depth=max_depth,
            max_pages=max_pages,
        )

    collected_items: list[dict[str, Any]] = []
    spider_errors: list[str] = []

    def collect_item(item: Any, response: Response, spider: Spider) -> None:
        if response.status >= 400:
            spider_errors.append(f"HTTP {response.status} returned for {response.url}")
            return

        collected_items.append(dict(item))

    def collect_spider_error(failure: Any, response: Response, spider: Spider) -> None:
        spider_errors.append(f"{failure.type.__name__}: {failure.getErrorMessage()}")

    process = CrawlerProcess(settings=settings)
    crawler = process.create_crawler(spiders[operation])
    crawler.signals.connect(collect_item, signal=signals.item_scraped)
    crawler.signals.connect(collect_spider_error, signal=signals.spider_error)

    process.crawl(crawler, **spider_arguments)
    process.start()

    if WorkerFailureRecorder.failures:
        raise RuntimeError(
            "Scrapy download failed: " + "; ".join(WorkerFailureRecorder.failures)
        )

    if spider_errors:
        raise RuntimeError("Scrapy spider failed: " + "; ".join(spider_errors))

    return collected_items


def main() -> int:
    try:
        payload = json.load(sys.stdin)

        if not isinstance(payload, dict):
            raise ValueError("Scrapy worker input must be a JSON object")

        results = _run_crawl(payload)
        print(RESULT_PREFIX + json.dumps(results))
        return 0
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
