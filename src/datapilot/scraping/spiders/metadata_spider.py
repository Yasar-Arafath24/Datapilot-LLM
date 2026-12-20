from collections.abc import Iterator
from urllib.parse import urlsplit

import scrapy
from scrapy.http import Response


class MetadataSpider(scrapy.Spider):
    """Extract basic metadata and headings from a website."""

    name = "datapilot_metadata"

    def __init__(self, start_url: str, **kwargs: object) -> None:
        super().__init__(**kwargs)

        cleaned_url = start_url.strip()
        parsed_url = urlsplit(cleaned_url)

        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            raise ValueError("A valid HTTP or HTTPS URL is required")

        self.start_urls = [cleaned_url]
        self.allowed_domains = [parsed_url.hostname]

    def parse(self, response: Response) -> Iterator[dict[str, object]]:
        """Extract metadata and headings from the response."""

        title = response.css("title::text").get(default="").strip()

        description = (
            response.css('meta[name="description"]::attr(content)')
            .get(default="")
            .strip()
        )

        headings = [
            heading.strip()
            for heading in response.css("h1::text").getall()
            if heading.strip()
        ]

        yield {
            "source_url": response.url,
            "title": title,
            "description": description,
            "headings": headings,
        }
