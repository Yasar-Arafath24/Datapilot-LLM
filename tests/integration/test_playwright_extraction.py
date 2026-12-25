from collections.abc import AsyncIterator, Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from textwrap import dedent
from threading import Thread
from time import sleep

import pytest
import pytest_asyncio

from datapilot.core.exceptions import ScrapingError, ScrapingTimeoutError
from datapilot.discovery.link_discovery import (
    LinkDiscoveryMode,
    LinkDiscoveryService,
    PlaywrightHTMLLinkProvider,
)
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.playwright_engine.browser_manager import (
    PlaywrightBrowserManager,
)
from datapilot.scraping.playwright_service import (
    PaginationConfig,
    PlaywrightExtractionConfig,
    PlaywrightHTMLExtractionService,
)


class DynamicWebsiteHandler(BaseHTTPRequestHandler):
    """Serve deterministic JavaScript pages for browser integration tests."""

    def do_GET(self) -> None:
        pages = {
            "/": """
                <title>Rendered Shell</title>
                <main id="content"></main>
                <script>
                    setTimeout(() => {
                        document.querySelector("#content").innerHTML =
                            '<h1>Rendered Heading</h1>'
                            + '<p>Rendered paragraph.</p>'
                            + '<a href="/next/1">Next page</a>'
                            + '<img src="/images/logo.png" alt="Logo">';
                    }, 30);
                </script>
            """,
            "/delayed": """
                <main id="content"></main>
                <script>
                    setTimeout(() => {
                        document.querySelector("#content").innerHTML =
                            '<h1 data-ready="true">Delayed Heading</h1>';
                    }, 100);
                </script>
            """,
            "/next/1": """
                <title>First</title><h1>First page</h1>
                <a class="next" href="/next/2">Next</a>
            """,
            "/next/2": """
                <title>Second</title><h1>Second page</h1>
                <a class="next" href="/next/1">Back</a>
            """,
            "/numbered/1": """
                <title>Number 1</title><h1>Page number 1</h1>
                <nav>
                    <a class="page" href="/numbered/1">1</a>
                    <a class="page" href="/numbered/2">2</a>
                    <a class="page" href="/numbered/3">3</a>
                </nav>
            """,
            "/numbered/2": """
                <title>Number 2</title><h1>Page number 2</h1>
                <nav>
                    <a class="page" href="/numbered/1">1</a>
                    <a class="page" href="/numbered/2">2</a>
                    <a class="page" href="/numbered/3">3</a>
                </nav>
            """,
            "/numbered/3": """
                <title>Number 3</title><h1>Page number 3</h1>
                <nav>
                    <a class="page" href="/numbered/1">1</a>
                    <a class="page" href="/numbered/2">2</a>
                    <a class="page" href="/numbered/3">3</a>
                </nav>
            """,
            "/load-more": """
                <h1>Load more</h1><p>First item</p>
                <button class="more">Load more</button>
                <script>
                    document.querySelector(".more").addEventListener("click", event => {
                        document.body.insertAdjacentHTML(
                            "beforeend", "<p>Second item</p>"
                        );
                        event.currentTarget.remove();
                    });
                </script>
            """,
            "/infinite": """
                <h1>Infinite list</h1><div style="height: 2000px"></div>
                <script>
                    let loaded = false;
                    window.addEventListener("scroll", () => {
                        if (!loaded && window.scrollY > 0) {
                            loaded = true;
                            document.body.insertAdjacentHTML(
                                "beforeend", "<p>Scrolled item</p>"
                            );
                        }
                    });
                </script>
            """,
            "/lazy-image": """
                <h1>Lazy image</h1><div style="height: 2000px"></div>
                <img data-src="/images/lazy.png" alt="Lazy image">
                <script>
                    window.addEventListener("scroll", () => {
                        const image = document.querySelector("img[data-src]");
                        if (image) {
                            image.src = image.dataset.src;
                        }
                    });
                </script>
            """,
            "/missing": "<h1>Missing</h1>",
        }
        if self.path == "/slow":
            sleep(0.25)
        status = 404 if self.path == "/missing" else 200
        content = dedent(pages.get(self.path, "<h1>Not found</h1>")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        try:
            self.wfile.write(content)
        except BrokenPipeError:
            return

    def log_message(self, format: str, *args: object) -> None:
        """Keep local test server logs out of the test output."""


@pytest.fixture
def dynamic_website() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), DynamicWebsiteHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest_asyncio.fixture(scope="module", loop_scope="module")
async def shared_browser_manager() -> AsyncIterator[PlaywrightBrowserManager]:
    async with PlaywrightBrowserManager() as manager:
        yield manager


@pytest.mark.asyncio(loop_scope="module")
async def test_browser_manager_starts_and_closes_browser() -> None:
    manager = PlaywrightBrowserManager()
    with pytest.raises(RuntimeError, match="test failure"):
        async with manager:
            assert manager._browser is not None
            assert manager._browser.is_connected()
            raise RuntimeError("test failure")

    assert manager._browser is None
    assert manager._playwright is None


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_extracts_javascript_content(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(browser_manager=shared_browser_manager)

    result = await service.extract(
        ScrapeTarget(dynamic_website + "/", "Dynamic Test"),
        wait_for_selector="#content h1",
    )

    assert result.title == "Rendered Shell"
    assert result.headings == ["Rendered Heading"]
    assert result.paragraphs == ["Rendered paragraph."]
    assert result.links == [{"text": "Next page", "url": dynamic_website + "/next/1"}]
    assert result.images == [
        {"src": dynamic_website + "/images/logo.png", "alt": "Logo"}
    ]


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_link_provider_finds_javascript_generated_anchors(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    provider = PlaywrightHTMLLinkProvider(browser_manager=shared_browser_manager)
    service = LinkDiscoveryService(dynamic_provider=provider)

    links = await service.discover(
        ScrapeTarget(dynamic_website + "/", "Dynamic Test"),
        mode=LinkDiscoveryMode.DYNAMIC,
        wait_for_selector="#content a",
    )

    assert len(links) == 1
    assert links[0].source_url == dynamic_website + "/"
    assert links[0].url == dynamic_website + "/next/1"
    assert links[0].anchor_text == "Next page"


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_waits_for_delayed_selector(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(
        browser_manager=shared_browser_manager,
        config=PlaywrightExtractionConfig(selector_timeout_ms=2_000),
    )

    result = await service.extract(
        ScrapeTarget(dynamic_website + "/delayed", "Delayed Test"),
        wait_for_selector='[data-ready="true"]',
    )

    assert result.headings == ["Delayed Heading"]


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_reports_http_errors(dynamic_website: str) -> None:
    service = PlaywrightHTMLExtractionService()

    with pytest.raises(ScrapingError, match="HTTP 404"):
        await service.extract(
            ScrapeTarget(dynamic_website + "/missing", "Missing Test")
        )

    assert service._browser_manager._browser is None
    assert service._browser_manager._playwright is None


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_reports_selector_timeout(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(
        browser_manager=shared_browser_manager,
        config=PlaywrightExtractionConfig(selector_timeout_ms=50),
    )

    with pytest.raises(ScrapingTimeoutError, match="timed out"):
        await service.extract(
            ScrapeTarget(dynamic_website + "/", "Timeout Test"),
            wait_for_selector="#never-present",
        )


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_reports_navigation_timeout(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(
        browser_manager=shared_browser_manager,
        config=PlaywrightExtractionConfig(navigation_timeout_ms=50),
    )

    with pytest.raises(ScrapingTimeoutError, match="timed out"):
        await service.extract(ScrapeTarget(dynamic_website + "/slow", "Slow Test"))


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_follows_next_pages_without_duplicates(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(browser_manager=shared_browser_manager)

    results = await service.extract_pages(
        ScrapeTarget(dynamic_website + "/next/1", "Pagination Test"),
        PaginationConfig(next_selector="a.next", max_pages=5),
    )

    assert [page.content.title for page in results] == ["First", "Second"]
    assert [page.source_url for page in results] == [
        dynamic_website + "/next/1",
        dynamic_website + "/next/2",
    ]


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_supports_page_number_pagination(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(browser_manager=shared_browser_manager)

    results = await service.extract_pages(
        ScrapeTarget(dynamic_website + "/numbered/1", "Page Number Test"),
        PaginationConfig(page_number_selector="a.page", max_pages=2),
    )

    assert [page.content.title for page in results] == ["Number 1", "Number 2"]


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_supports_load_more(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(browser_manager=shared_browser_manager)

    results = await service.extract_pages(
        ScrapeTarget(dynamic_website + "/load-more", "Load More Test"),
        PaginationConfig(load_more_selector="button.more", max_pages=3),
    )

    assert len(results) == 1
    assert results[0].content.paragraphs == ["First item", "Second item"]


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_scrolls_for_lazy_content(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(
        browser_manager=shared_browser_manager,
        config=PlaywrightExtractionConfig(scroll_delay_ms=50),
    )

    result = await service.extract_pages(
        ScrapeTarget(dynamic_website + "/infinite", "Infinite Scroll Test"),
        PaginationConfig(max_pages=1, scroll_iterations=2),
    )

    assert result[0].content.paragraphs == ["Scrolled item"]


@pytest.mark.asyncio(loop_scope="module")
async def test_dynamic_service_loads_lazy_images_after_scrolling(
    dynamic_website: str,
    shared_browser_manager: PlaywrightBrowserManager,
) -> None:
    service = PlaywrightHTMLExtractionService(
        browser_manager=shared_browser_manager,
        config=PlaywrightExtractionConfig(scroll_delay_ms=50),
    )

    result = await service.extract(
        ScrapeTarget(dynamic_website + "/lazy-image", "Lazy Image Test")
    )

    assert result.images == [
        {"src": dynamic_website + "/images/lazy.png", "alt": "Lazy image"}
    ]


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"navigation_timeout_ms": 0}, "Navigation timeout"),
        ({"selector_timeout_ms": 0}, "Selector timeout"),
        ({"wait_until": "unsupported"}, "wait strategy"),
        ({"scroll_iterations": -1}, "Scroll iterations"),
        ({"scroll_delay_ms": -1}, "Scroll delay"),
    ],
)
def test_playwright_config_rejects_invalid_values(
    arguments: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        PlaywrightExtractionConfig(**arguments)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"max_pages": 0}, "Maximum pages"),
        ({"scroll_iterations": -1}, "Scroll iterations"),
        ({"next_selector": ""}, "Next-page selector"),
        ({"page_number_selector": ""}, "Page-number selector"),
        ({"load_more_selector": ""}, "Load-more selector"),
        (
            {
                "next_selector": "a.next",
                "page_number_selector": "a.page",
            },
            "only one",
        ),
    ],
)
def test_pagination_config_rejects_invalid_values(
    arguments: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        PaginationConfig(**arguments)
