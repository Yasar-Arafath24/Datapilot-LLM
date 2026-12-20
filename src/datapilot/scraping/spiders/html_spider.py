from collections.abc import Iterator
from urllib.parse import urlsplit

import scrapy
from scrapy.http import Response


class HTMLSpider(scrapy.Spider):
    """Fetch raw HTML content from a website."""

    name = "datapilot_html"

    def __init__(self, start_url: str, **kwargs: object) -> None:
        super().__init__(**kwargs)

        cleaned_url = start_url.strip()
        parsed_url = urlsplit(cleaned_url)

        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            raise ValueError("A valid HTTP or HTTPS URL is required")

        self.start_urls = [cleaned_url]
        self.allowed_domains = [parsed_url.hostname]

    def parse(self, response: Response) -> Iterator[dict[str, str]]:
        """Return the raw HTML and its final response URL."""

        yield {
            "source_url": response.url,
            "html": response.text,
        }
