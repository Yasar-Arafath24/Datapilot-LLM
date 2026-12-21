from collections.abc import Iterator
from urllib.parse import urlsplit

from scrapy.http import Response
from scrapy.linkextractors import LinkExtractor
from scrapy.spiders import CrawlSpider, Rule


class MultiPageHTMLSpider(CrawlSpider):
    """Crawl internal website pages and collect their raw HTML."""

    name = "datapilot_multi_page"

    rules = (
        Rule(
            LinkExtractor(
                unique=True,
                canonicalize=True,
            ),
            callback="parse_page",
            follow=True,
        ),
    )

    def __init__(
        self,
        start_url: str,
        max_depth: int = 2,
        max_pages: int = 10,
        **kwargs: object,
    ) -> None:
        super().__init__(**kwargs)

        cleaned_url = start_url.strip()
        parsed_url = urlsplit(cleaned_url)

        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            raise ValueError("A valid HTTP or HTTPS URL is required")

        if max_depth < 0:
            raise ValueError("Maximum depth cannot be negative")

        if max_pages < 1:
            raise ValueError("Maximum pages must be at least 1")

        self.start_urls = [cleaned_url]
        self.allowed_domains = [parsed_url.hostname]
        self.max_depth = max_depth
        self.max_pages = max_pages

        self._page_count = 0

    def parse_start_url(
        self,
        response: Response,
        **kwargs: object,
    ) -> Iterator[dict[str, object]]:
        """Extract content from the starting page."""

        yield from self.parse_page(response)

    def parse_page(
        self,
        response: Response,
    ) -> Iterator[dict[str, object]]:
        """Collect HTML and metadata from each crawled page."""

        if self._page_count >= self.max_pages:
            return

        self._page_count += 1

        yield {
            "source_url": response.url,
            "html": response.text,
            "depth": response.meta.get("depth", 0),
        }
