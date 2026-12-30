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


class HTMLExtractionService:
    """Coordinate website fetching and structured HTML extraction."""

    def __init__(
        self,
        runner: ScrapyEngineRunner | None = None,
        parser: BeautifulSoupHTMLParser | None = None,
    ) -> None:
        self._runner = runner
        self._parser = parser or BeautifulSoupHTMLParser()

    def extract(self, target: ScrapeTarget) -> HTMLExtractionResult:
        """Fetch a webpage and return its structured content."""

        try:
            runner = self._runner or ScrapyEngineRunner()
            results = runner.crawl_html(target.url)

        except ScrapingError:
            raise
        except Exception as error:
            raise ScrapingError(f"Failed to fetch website: {target.url}") from error

        if not results:
            raise ScrapingError(f"No HTML content received from website: {target.url}")

        html = results[0].get("html", "")
        source_url = results[0].get("source_url", target.url)

        if not isinstance(html, str) or not html.strip():
            raise ScrapingError(f"Website returned empty HTML: {target.url}")

        try:
            return self._parser.parse(
                html=html,
                base_url=source_url,
            )

        except Exception as error:
            raise ExtractionError(
                f"Failed to parse website content: {target.url}"
            ) from error
