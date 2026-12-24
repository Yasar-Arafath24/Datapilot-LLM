from dataclasses import dataclass
from typing import Literal
from urllib.parse import urljoin, urlsplit, urlunsplit

from playwright.async_api import Page
from playwright.async_api import TimeoutError as PlaywrightTimeoutError

from datapilot.core.exceptions import (
    ExtractionError,
    ScrapingError,
    ScrapingTimeoutError,
)
from datapilot.scraping.html_parser import (
    BeautifulSoupHTMLParser,
    HTMLExtractionResult,
)
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.playwright_engine.browser_manager import (
    BrowserConfig,
    PlaywrightBrowserManager,
)

WaitUntil = Literal["commit", "domcontentloaded", "load", "networkidle"]


@dataclass(frozen=True, slots=True)
class PlaywrightExtractionConfig:
    """Navigation, selector, and controlled scrolling defaults."""

    navigation_timeout_ms: int = 30_000
    selector_timeout_ms: int = 10_000
    wait_until: WaitUntil = "domcontentloaded"
    scroll_iterations: int = 0
    scroll_delay_ms: int = 100
    user_agent: str | None = None

    def __post_init__(self) -> None:
        if self.navigation_timeout_ms < 1:
            raise ValueError("Navigation timeout must be at least 1 millisecond")
        if self.selector_timeout_ms < 1:
            raise ValueError("Selector timeout must be at least 1 millisecond")
        if self.wait_until not in {"commit", "domcontentloaded", "load", "networkidle"}:
            raise ValueError("Unsupported Playwright navigation wait strategy")
        if self.scroll_iterations < 0:
            raise ValueError("Scroll iterations cannot be negative")
        if self.scroll_delay_ms < 0:
            raise ValueError("Scroll delay cannot be negative")
        if self.user_agent is not None and not self.user_agent.strip():
            raise ValueError("User agent cannot be empty")


@dataclass(frozen=True, slots=True)
class PaginationConfig:
    """Bounded selector-driven pagination and infinite-scroll options."""

    next_selector: str | None = None
    page_number_selector: str | None = None
    load_more_selector: str | None = None
    max_pages: int = 10
    scroll_iterations: int = 0

    def __post_init__(self) -> None:
        if self.max_pages < 1:
            raise ValueError("Maximum pages must be at least 1")
        if self.scroll_iterations < 0:
            raise ValueError("Scroll iterations cannot be negative")
        if self.next_selector is not None and not self.next_selector.strip():
            raise ValueError("Next-page selector cannot be empty")
        if (
            self.page_number_selector is not None
            and not self.page_number_selector.strip()
        ):
            raise ValueError("Page-number selector cannot be empty")
        if self.load_more_selector is not None and not self.load_more_selector.strip():
            raise ValueError("Load-more selector cannot be empty")
        configured_pagination = [
            self.next_selector,
            self.page_number_selector,
            self.load_more_selector,
        ]
        if sum(selector is not None for selector in configured_pagination) > 1:
            raise ValueError(
                "Configure only one of next-page, page-number, or load-more"
            )


@dataclass(slots=True)
class DynamicPageExtractionResult:
    """Structured extraction for one browser-rendered page."""

    source_url: str
    content: HTMLExtractionResult


class PlaywrightHTMLExtractionService:
    """Render a page with Playwright, then reuse the BeautifulSoup parser.

    An injected browser manager remains caller-owned; the default manager is
    started and closed around each extraction operation.
    """

    def __init__(
        self,
        browser_manager: PlaywrightBrowserManager | None = None,
        parser: BeautifulSoupHTMLParser | None = None,
        config: PlaywrightExtractionConfig | None = None,
    ) -> None:
        self._config = config or PlaywrightExtractionConfig()
        self._owns_browser_manager = browser_manager is None
        self._browser_manager = browser_manager or PlaywrightBrowserManager(
            BrowserConfig(user_agent=self._config.user_agent)
        )
        self._parser = parser or BeautifulSoupHTMLParser()

    async def extract(
        self,
        target: ScrapeTarget,
        wait_for_selector: str | None = None,
    ) -> HTMLExtractionResult:
        """Render and extract a single target page."""

        results = await self.extract_pages(
            target,
            pagination=PaginationConfig(
                max_pages=1,
                scroll_iterations=self._config.scroll_iterations,
            ),
            wait_for_selector=wait_for_selector,
        )
        return results[0].content

    async def extract_pages(
        self,
        target: ScrapeTarget,
        pagination: PaginationConfig | None = None,
        wait_for_selector: str | None = None,
    ) -> list[DynamicPageExtractionResult]:
        """Extract pages using bounded next links, load-more, or scrolling."""

        options = pagination or PaginationConfig(
            max_pages=1,
            scroll_iterations=self._config.scroll_iterations,
        )
        if wait_for_selector is not None and not wait_for_selector.strip():
            raise ValueError("Wait selector cannot be empty")

        try:
            if self._owns_browser_manager:
                async with self._browser_manager:
                    extracted = await self._extract_with_browser(
                        target,
                        options,
                        wait_for_selector,
                    )
            else:
                await self._browser_manager.start()
                extracted = await self._extract_with_browser(
                    target,
                    options,
                    wait_for_selector,
                )
        except PlaywrightTimeoutError as error:
            raise ScrapingTimeoutError(
                f"Playwright timed out while extracting {target.url}"
            ) from error
        except ScrapingError:
            raise
        except Exception as error:
            raise ScrapingError(
                f"Playwright failed to extract website: {target.url}"
            ) from error

        if not extracted:
            raise ScrapingError(f"No rendered HTML received from website: {target.url}")

        return extracted

    async def _extract_with_browser(
        self,
        target: ScrapeTarget,
        options: PaginationConfig,
        wait_for_selector: str | None,
    ) -> list[DynamicPageExtractionResult]:
        extracted: list[DynamicPageExtractionResult] = []
        visited: set[str] = set()
        current_url = target.url

        async with self._browser_manager.page(
            user_agent=self._config.user_agent
        ) as page:
            for _ in range(options.max_pages):
                normalized_url = self._normalize_url(current_url)
                if normalized_url in visited:
                    break
                visited.add(normalized_url)

                await self._navigate(page, current_url, wait_for_selector)
                await self._scroll(page, options.scroll_iterations)

                if options.load_more_selector:
                    await self._click_load_more(
                        page,
                        options.load_more_selector,
                        options.max_pages - 1,
                    )

                page_url = page.url
                if self._normalize_url(page_url) in visited and page_url != current_url:
                    break
                visited.add(self._normalize_url(page_url))
                extracted.append(self._parse_page(await page.content(), page_url))

                pagination_selector = (
                    options.next_selector or options.page_number_selector
                )
                if not pagination_selector:
                    break

                next_url = await self._next_page_url(
                    page,
                    pagination_selector,
                    page_url,
                    visited,
                    page_number_mode=options.page_number_selector is not None,
                )
                if next_url is None or self._normalize_url(next_url) in visited:
                    break
                if not self._same_origin(target.url, next_url):
                    break
                current_url = next_url

        return extracted

    async def _navigate(
        self,
        page: Page,
        url: str,
        wait_for_selector: str | None,
    ) -> None:
        page.set_default_navigation_timeout(self._config.navigation_timeout_ms)
        page.set_default_timeout(self._config.selector_timeout_ms)
        response = await page.goto(
            url,
            wait_until=self._config.wait_until,
            timeout=self._config.navigation_timeout_ms,
        )

        if response is None:
            raise ScrapingError(f"Navigation returned no response: {url}")
        if response.status >= 400:
            raise ScrapingError(f"Website returned HTTP {response.status} for {url}")
        if wait_for_selector is not None:
            await page.wait_for_selector(
                wait_for_selector,
                timeout=self._config.selector_timeout_ms,
            )

    async def _scroll(self, page: Page, iterations: int) -> None:
        for _ in range(iterations):
            await page.evaluate("window.scrollBy(0, window.innerHeight)")
            await page.wait_for_timeout(self._config.scroll_delay_ms)

        if iterations:
            await page.evaluate("window.scrollTo(0, 0)")

    async def _click_load_more(
        self,
        page: Page,
        selector: str,
        click_limit: int,
    ) -> None:
        for _ in range(click_limit):
            button = page.locator(selector).first
            if await button.count() == 0 or not await button.is_enabled():
                break

            await page.evaluate(
                """() => {
                    window.__datapilotMutationCount = 0;
                    window.__datapilotMutationObserver = new MutationObserver(() => {
                        window.__datapilotMutationCount += 1;
                    });
                    window.__datapilotMutationObserver.observe(
                        document.documentElement,
                        {
                            attributes: true,
                            childList: true,
                            characterData: true,
                            subtree: true
                        }
                    );
                }"""
            )
            try:
                await button.click()
                await page.wait_for_function(
                    "() => window.__datapilotMutationCount > 0",
                    timeout=self._config.selector_timeout_ms,
                )
            except PlaywrightTimeoutError:
                break
            finally:
                await page.evaluate(
                    "() => window.__datapilotMutationObserver.disconnect()"
                )

    async def _next_page_url(
        self,
        page: Page,
        selector: str,
        current_url: str,
        visited: set[str],
        page_number_mode: bool,
    ) -> str | None:
        links = page.locator(selector)
        if await links.count() == 0:
            return None

        for index in range(await links.count()):
            link = links.nth(index)
            if not await link.is_enabled():
                continue

            href = await link.get_attribute("href")
            if href:
                next_url = urljoin(current_url, href)
                if not page_number_mode or self._normalize_url(next_url) not in visited:
                    return next_url

            if page_number_mode:
                continue

            await link.click()
            break

        next_url = page.url
        if self._normalize_url(next_url) == self._normalize_url(current_url):
            return None
        return next_url

    def _parse_page(self, html: str, source_url: str) -> DynamicPageExtractionResult:
        if not html.strip():
            raise ScrapingError(f"Website returned empty rendered HTML: {source_url}")

        try:
            content = self._parser.parse(html=html, base_url=source_url)
        except Exception as error:
            raise ExtractionError(
                f"Failed to parse rendered website content: {source_url}"
            ) from error

        return DynamicPageExtractionResult(source_url=source_url, content=content)

    @staticmethod
    def _normalize_url(url: str) -> str:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ""))

    @staticmethod
    def _same_origin(first_url: str, second_url: str) -> bool:
        first = urlsplit(first_url)
        second = urlsplit(second_url)
        return (first.scheme.lower(), first.netloc.lower()) == (
            second.scheme.lower(),
            second.netloc.lower(),
        )
