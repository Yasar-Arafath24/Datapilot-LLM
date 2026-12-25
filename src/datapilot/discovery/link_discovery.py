import asyncio
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from playwright.async_api import TimeoutError as PlaywrightTimeoutError
from scrapy.http import HtmlResponse, Request
from scrapy.linkextractors import LinkExtractor

from datapilot.core.exceptions import ScrapingError, ScrapingTimeoutError
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.playwright_engine.browser_manager import (
    BrowserConfig,
    PlaywrightBrowserManager,
)
from datapilot.scraping.playwright_service import (
    PlaywrightExtractionConfig,
)
from datapilot.scraping.scrapy_engine.runner import ScrapyEngineRunner


class LinkDiscoveryMode(StrEnum):
    """Choose whether links come from static HTML or a rendered browser page."""

    STATIC = "static"
    DYNAMIC = "dynamic"


class LinkDiscoveryMethod(StrEnum):
    """Describe how an anchor link was discovered."""

    HTML_ANCHOR = "html_anchor"
    BROWSER_RENDERED_ANCHOR = "browser_rendered_anchor"
    SITEMAP = "sitemap"


@dataclass(frozen=True, slots=True)
class LinkCandidate:
    """An anchor link and the page that exposed it."""

    source_url: str
    url: str
    anchor_text: str
    method: LinkDiscoveryMethod


class ScrapyHTMLLinkProvider:
    """Fetch static HTML with Scrapy and extract its anchor elements."""

    def __init__(
        self,
        runner_factory: Callable[[], ScrapyEngineRunner] | None = None,
    ) -> None:
        self._runner_factory = runner_factory or ScrapyEngineRunner

    def discover(self, target: ScrapeTarget) -> list[LinkCandidate]:
        """Return links from one fetched page; crawling is a later concern."""

        results = self._runner_factory().crawl_html(target.url)
        if not results:
            raise ScrapingError(f"No HTML content received from {target.url}")

        html = results[0].get("html")
        source_url = results[0].get("source_url", target.url)
        if not isinstance(html, str) or not html.strip():
            raise ScrapingError(f"Website returned empty HTML: {target.url}")
        if not isinstance(source_url, str) or not source_url.strip():
            raise ScrapingError(f"Scrapy returned an invalid source URL: {target.url}")

        request = Request(source_url)
        response = HtmlResponse(
            url=source_url,
            request=request,
            body=html.encode("utf-8"),
            encoding="utf-8",
        )
        links = LinkExtractor(
            canonicalize=False,
            deny_extensions=(),
            schemes=("http", "https", "javascript", "mailto", "tel"),
            unique=False,
        ).extract_links(response)

        return [
            LinkCandidate(
                source_url=source_url,
                url=link.url,
                anchor_text=" ".join(link.text.split()),
                method=LinkDiscoveryMethod.HTML_ANCHOR,
            )
            for link in links
        ]


class PlaywrightHTMLLinkProvider:
    """Discover anchors from the live DOM after browser-side rendering."""

    def __init__(
        self,
        browser_manager: PlaywrightBrowserManager | None = None,
        config: PlaywrightExtractionConfig | None = None,
    ) -> None:
        self._config = config or PlaywrightExtractionConfig()
        self._owns_browser_manager = browser_manager is None
        self._browser_manager = browser_manager or PlaywrightBrowserManager(
            BrowserConfig(user_agent=self._config.user_agent)
        )

    async def discover(
        self,
        target: ScrapeTarget,
        wait_for_selector: str | None = None,
    ) -> list[LinkCandidate]:
        """Navigate to one page and return its current DOM anchor elements."""

        if wait_for_selector is not None and not wait_for_selector.strip():
            raise ValueError("Wait selector cannot be empty")

        try:
            if self._owns_browser_manager:
                async with self._browser_manager:
                    return await self._discover_with_browser(
                        target,
                        wait_for_selector,
                    )

            await self._browser_manager.start()
            return await self._discover_with_browser(target, wait_for_selector)
        except PlaywrightTimeoutError as error:
            raise ScrapingTimeoutError(
                f"Playwright timed out while discovering links from {target.url}"
            ) from error
        except ScrapingError:
            raise
        except Exception as error:
            raise ScrapingError(
                f"Playwright failed to discover links from {target.url}"
            ) from error

    async def _discover_with_browser(
        self,
        target: ScrapeTarget,
        wait_for_selector: str | None,
    ) -> list[LinkCandidate]:
        async with self._browser_manager.page(
            user_agent=self._config.user_agent
        ) as page:
            page.set_default_navigation_timeout(self._config.navigation_timeout_ms)
            response = await page.goto(
                target.url,
                wait_until=self._config.wait_until,
                timeout=self._config.navigation_timeout_ms,
            )
            if response is None:
                raise ScrapingError(f"Navigation returned no response: {target.url}")
            if response.status >= 400:
                raise ScrapingError(
                    f"Website returned HTTP {response.status} for {target.url}"
                )
            if wait_for_selector is not None:
                await page.wait_for_selector(
                    wait_for_selector,
                    timeout=self._config.selector_timeout_ms,
                )

            source_url = page.url
            anchors = await page.locator("a[href]").evaluate_all(
                """elements => elements.map(anchor => ({
                    url: anchor.href,
                    text: anchor.innerText
                }))"""
            )

        return [
            LinkCandidate(
                source_url=source_url,
                url=anchor["url"],
                anchor_text=" ".join(anchor["text"].split()),
                method=LinkDiscoveryMethod.BROWSER_RENDERED_ANCHOR,
            )
            for anchor in anchors
            if isinstance(anchor, dict)
            and isinstance(anchor.get("url"), str)
            and isinstance(anchor.get("text"), str)
        ]


class LinkDiscoveryService:
    """Select a static or rendered link provider for one website entry point."""

    def __init__(
        self,
        static_provider: ScrapyHTMLLinkProvider | None = None,
        dynamic_provider: PlaywrightHTMLLinkProvider | None = None,
    ) -> None:
        self._static_provider = static_provider or ScrapyHTMLLinkProvider()
        self._dynamic_provider = dynamic_provider or PlaywrightHTMLLinkProvider()

    async def discover(
        self,
        target: ScrapeTarget,
        mode: LinkDiscoveryMode = LinkDiscoveryMode.STATIC,
        wait_for_selector: str | None = None,
    ) -> list[LinkCandidate]:
        """Discover anchor links without following them or filtering URLs."""

        if mode is LinkDiscoveryMode.STATIC:
            return await asyncio.to_thread(self._static_provider.discover, target)

        if mode is LinkDiscoveryMode.DYNAMIC:
            return await self._dynamic_provider.discover(
                target,
                wait_for_selector=wait_for_selector,
            )

        raise ValueError(f"Unsupported link discovery mode: {mode!r}")
