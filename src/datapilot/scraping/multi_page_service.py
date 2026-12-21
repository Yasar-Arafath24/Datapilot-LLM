from dataclasses import dataclass

from datapilot.core.exceptions import (
    ExtractionError,
    ScrapingError,
)
from datapilot.scraping.html_parser import (
    BeautifulSoupHTMLParser,
    HTMLExtractionResult,
)
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.scrapy_engine.runner import ScrapyEngineRunner


@dataclass(slots=True)
class MultiPageExtractionResult:
    """Structured extraction result for one crawled website page."""

    source_url: str
    depth: int
    content: HTMLExtractionResult


class MultiPageHTMLExtractionService:
    """Coordinate multi-page crawling and structured HTML extraction."""

    def __init__(
        self,
        runner: ScrapyEngineRunner | None = None,
        parser: BeautifulSoupHTMLParser | None = None,
    ) -> None:
        self._runner = runner or ScrapyEngineRunner()
        self._parser = parser or BeautifulSoupHTMLParser()

    def extract(
        self,
        target: ScrapeTarget,
        max_depth: int = 2,
        max_pages: int = 10,
    ) -> list[MultiPageExtractionResult]:
        """Crawl a website and parse every collected page."""

        if max_depth < 0:
            raise ValueError("Maximum depth cannot be negative")

        if max_pages < 1:
            raise ValueError("Maximum pages must be at least 1")

        try:
            results = self._runner.crawl_website(
                start_url=target.url,
                max_depth=max_depth,
                max_pages=max_pages,
            )

        except ScrapingError:
            raise
        except Exception as error:
            raise ScrapingError(f"Failed to crawl website: {target.url}") from error

        if not results:
            raise ScrapingError(f"No pages were collected from website: {target.url}")

        extracted_pages = []

        for result in results:
            html = result.get("html")
            source_url = result.get("source_url")
            depth = result.get("depth")

            if not isinstance(html, str) or not html.strip():
                raise ScrapingError(f"Empty HTML received from page: {source_url}")

            if not isinstance(source_url, str) or not source_url.strip():
                raise ScrapingError("A crawled page is missing its source URL.")

            if not isinstance(depth, int) or depth < 0:
                raise ScrapingError(
                    f"Invalid crawl depth received for page: {source_url}"
                )

            try:
                content = self._parser.parse(
                    html=html,
                    base_url=source_url,
                )

            except Exception as error:
                raise ExtractionError(
                    f"Failed to parse crawled page: {source_url}"
                ) from error

            extracted_pages.append(
                MultiPageExtractionResult(
                    source_url=source_url,
                    depth=depth,
                    content=content,
                )
            )

        return extracted_pages
