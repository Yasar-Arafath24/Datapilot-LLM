from unittest.mock import AsyncMock, Mock

import pytest

from datapilot.core.exceptions import ScrapingError
from datapilot.discovery.link_discovery import (
    LinkCandidate,
    LinkDiscoveryMethod,
    LinkDiscoveryMode,
    LinkDiscoveryService,
    ScrapyHTMLLinkProvider,
)
from datapilot.scraping.models import ScrapeTarget


def test_scrapy_provider_extracts_all_anchors_and_preserves_query() -> None:
    runner = Mock()
    runner.crawl_html.return_value = [
        {
            "source_url": "https://example.test/team/start?region=us",
            "html": """
                <nav>
                    <a href="../careers/"> Careers </a>
                    <a href="../careers/">Repeated Careers</a>
                </nav>
                <a href="/jobs?id=2&amp;team=ai#engineer">AI Engineer</a>
                <a href="mailto:jobs@example.test">Email recruiting</a>
                <a href="javascript:void(0)">Open menu</a>
            """,
        }
    ]
    provider = ScrapyHTMLLinkProvider(runner_factory=lambda: runner)

    links = provider.discover(ScrapeTarget("https://example.test/", "Example"))

    assert links == [
        LinkCandidate(
            source_url="https://example.test/team/start?region=us",
            url="https://example.test/careers/",
            anchor_text="Careers",
            method=LinkDiscoveryMethod.HTML_ANCHOR,
        ),
        LinkCandidate(
            source_url="https://example.test/team/start?region=us",
            url="https://example.test/careers/",
            anchor_text="Repeated Careers",
            method=LinkDiscoveryMethod.HTML_ANCHOR,
        ),
        LinkCandidate(
            source_url="https://example.test/team/start?region=us",
            url="https://example.test/jobs?id=2&team=ai#engineer",
            anchor_text="AI Engineer",
            method=LinkDiscoveryMethod.HTML_ANCHOR,
        ),
        LinkCandidate(
            source_url="https://example.test/team/start?region=us",
            url="mailto:jobs@example.test",
            anchor_text="Email recruiting",
            method=LinkDiscoveryMethod.HTML_ANCHOR,
        ),
        LinkCandidate(
            source_url="https://example.test/team/start?region=us",
            url="javascript:void(0)",
            anchor_text="Open menu",
            method=LinkDiscoveryMethod.HTML_ANCHOR,
        ),
    ]
    runner.crawl_html.assert_called_once_with("https://example.test/")


@pytest.mark.parametrize(
    "crawl_results",
    [
        [],
        [{"source_url": "https://example.test/", "html": ""}],
        [{"source_url": "", "html": "<a href='/jobs'>Jobs</a>"}],
    ],
)
def test_scrapy_provider_reports_missing_or_invalid_html(
    crawl_results: list[dict[str, str]],
) -> None:
    runner = Mock()
    runner.crawl_html.return_value = crawl_results
    provider = ScrapyHTMLLinkProvider(runner_factory=lambda: runner)

    with pytest.raises(ScrapingError):
        provider.discover(ScrapeTarget("https://example.test/", "Example"))


@pytest.mark.asyncio
async def test_link_discovery_service_defaults_to_static_provider() -> None:
    candidate = LinkCandidate(
        source_url="https://example.test/",
        url="https://example.test/jobs",
        anchor_text="Jobs",
        method=LinkDiscoveryMethod.HTML_ANCHOR,
    )
    static_provider = Mock()
    static_provider.discover.return_value = [candidate]
    dynamic_provider = Mock()
    service = LinkDiscoveryService(static_provider, dynamic_provider)
    target = ScrapeTarget("https://example.test/", "Example")

    assert await service.discover(target) == [candidate]

    static_provider.discover.assert_called_once_with(target)
    dynamic_provider.discover.assert_not_called()


@pytest.mark.asyncio
async def test_link_discovery_service_selects_dynamic_provider() -> None:
    candidate = LinkCandidate(
        source_url="https://example.test/",
        url="https://example.test/jobs",
        anchor_text="Jobs",
        method=LinkDiscoveryMethod.BROWSER_RENDERED_ANCHOR,
    )
    static_provider = Mock()
    dynamic_provider = Mock()
    dynamic_provider.discover = AsyncMock(return_value=[candidate])
    service = LinkDiscoveryService(static_provider, dynamic_provider)
    target = ScrapeTarget("https://example.test/", "Example")

    assert await service.discover(
        target,
        mode=LinkDiscoveryMode.DYNAMIC,
        wait_for_selector="nav a",
    ) == [candidate]

    dynamic_provider.discover.assert_called_once_with(
        target,
        wait_for_selector="nav a",
    )
    static_provider.discover.assert_not_called()
