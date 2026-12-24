import asyncio
from enum import StrEnum

from datapilot.scraping.html_parser import HTMLExtractionResult
from datapilot.scraping.html_service import HTMLExtractionService
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.playwright_service import PlaywrightHTMLExtractionService


class ExtractionMode(StrEnum):
    """Available HTML extraction engines."""

    STATIC = "static"
    DYNAMIC = "dynamic"


class HTMLExtractionStrategy:
    """Select static Scrapy extraction by default or opt into browser rendering."""

    def __init__(
        self,
        static_service: HTMLExtractionService | None = None,
        dynamic_service: PlaywrightHTMLExtractionService | None = None,
    ) -> None:
        self._static_service = static_service or HTMLExtractionService()
        self._dynamic_service = dynamic_service or PlaywrightHTMLExtractionService()

    async def extract(
        self,
        target: ScrapeTarget,
        mode: ExtractionMode = ExtractionMode.STATIC,
        wait_for_selector: str | None = None,
    ) -> HTMLExtractionResult:
        """Run the selected service without starting an unused browser."""

        if mode is ExtractionMode.STATIC:
            return await asyncio.to_thread(self._static_service.extract, target)

        if mode is ExtractionMode.DYNAMIC:
            return await self._dynamic_service.extract(
                target,
                wait_for_selector=wait_for_selector,
            )

        raise ValueError(f"Unsupported extraction mode: {mode!r}")
