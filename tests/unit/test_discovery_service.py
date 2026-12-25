from collections.abc import Callable
from unittest.mock import AsyncMock
from urllib.robotparser import RobotFileParser

import pytest

from datapilot.discovery.link_discovery import (
    LinkCandidate,
    LinkDiscoveryMethod,
    LinkDiscoveryMode,
)
from datapilot.discovery.models import DiscoveryMethod
from datapilot.discovery.robots import RobotsInspection, RobotsPolicy
from datapilot.discovery.service import DiscoveryConfig, URLDiscoveryService
from datapilot.discovery.sitemap import SitemapDiscoveryResult
from datapilot.discovery.url_filter import URLFilterConfig
from datapilot.scraping.models import ScrapeTarget


def create_inspection(
    origin: str,
    disallow: tuple[str, ...] = (),
) -> RobotsInspection:
    parser = RobotFileParser()
    parser.parse(["User-agent: *", *(f"Disallow: {path}" for path in disallow)])
    return RobotsInspection(
        policy=RobotsPolicy(
            robots_url=f"{origin.rstrip('/')}/robots.txt",
            user_agent="DataPilotAI/0.1",
            _parser=parser,
        ),
        sitemap_urls=(),
        status_code=404,
    )


def create_candidate(
    url: str,
    anchor_text: str,
    source_url: str = "https://example.test/",
) -> LinkCandidate:
    return LinkCandidate(
        source_url=source_url,
        url=url,
        anchor_text=anchor_text,
        method=LinkDiscoveryMethod.HTML_ANCHOR,
    )


def create_sitemap_result(
    urls: tuple[str, ...] = (),
    sources: tuple[str, ...] = (),
) -> SitemapDiscoveryResult:
    return SitemapDiscoveryResult(
        sitemaps_processed=(),
        urls=urls,
        url_sources=sources,
        robots=create_inspection("https://example.test"),
    )


def create_service(
    *,
    config: DiscoveryConfig | None = None,
    link_provider: Callable[..., object] | None = None,
    sitemap_result: SitemapDiscoveryResult | None = None,
    robots_side_effect: Callable[[str], RobotsInspection] | None = None,
) -> tuple[URLDiscoveryService, AsyncMock, AsyncMock, AsyncMock]:
    link_discovery = AsyncMock()
    if link_provider is not None:
        link_discovery.discover.side_effect = link_provider
    sitemap_discovery = AsyncMock()
    sitemap_discovery.discover.return_value = sitemap_result or create_sitemap_result()
    robots_service = AsyncMock()
    robots_service.inspect.side_effect = robots_side_effect or (
        lambda url: create_inspection(url)
    )
    return (
        URLDiscoveryService(
            config=config,
            link_discovery=link_discovery,
            sitemap_discovery=sitemap_discovery,
            robots_service=robots_service,
        ),
        link_discovery,
        sitemap_discovery,
        robots_service,
    )


@pytest.mark.asyncio
async def test_discovery_orchestrates_links_sitemaps_and_ranking() -> None:
    seed = "https://example.test/"

    async def provide_links(target: ScrapeTarget, **_: object) -> list[LinkCandidate]:
        if target.url == seed:
            return [
                create_candidate("/careers", "Careers"),
                create_candidate("/jobs/ai-engineer", "AI Engineer"),
            ]
        return []

    sitemap = create_sitemap_result(
        urls=(
            "https://example.test/jobs/ai-engineer",
            "https://example.test/jobs/data-analyst",
        ),
        sources=("https://example.test/sitemap.xml",) * 2,
    )
    service, link_discovery, sitemap_discovery, robots_service = create_service(
        config=DiscoveryConfig(max_depth=1, max_urls=4),
        link_provider=provide_links,
        sitemap_result=sitemap,
    )

    results = await service.discover(
        ScrapeTarget(seed, "Example"),
        "Find AI engineer jobs",
    )

    assert [result.normalized_url for result in results] == [
        "https://example.test/jobs/ai-engineer",
        "https://example.test/jobs/data-analyst",
        seed,
        "https://example.test/careers",
    ]
    job = results[0]
    assert job.original_url == "https://example.test/jobs/ai-engineer"
    assert job.anchor_text == "AI Engineer"
    assert job.discovery_method is DiscoveryMethod.HTML_ANCHOR
    assert job.source_url == seed
    assert job.relevance_score == 53.33
    assert link_discovery.discover.await_count == 1
    sitemap_discovery.discover.assert_awaited_once()
    robots_service.inspect.assert_awaited_once()


@pytest.mark.asyncio
async def test_discovery_respects_robots_for_seed_and_external_domains() -> None:
    seed = "https://example.test/"

    async def provide_links(target: ScrapeTarget, **_: object) -> list[LinkCandidate]:
        return [
            create_candidate("/blocked", "AI Engineer"),
            create_candidate("https://careers.other.test/jobs/ai", "AI Engineer"),
        ]

    def inspect(url: str) -> RobotsInspection:
        blocked = ("/blocked",) if url.rstrip("/") == "https://example.test" else ()
        return create_inspection(url, blocked)

    config = DiscoveryConfig(
        include_sitemaps=False,
        max_depth=1,
        url_filter=URLFilterConfig(
            internal_only=False,
            allowed_domains=("example.test", "careers.other.test"),
        ),
    )
    service, _, _, robots_service = create_service(
        config=config,
        link_provider=provide_links,
        robots_side_effect=inspect,
    )

    results = await service.discover(
        ScrapeTarget(seed, "Example"),
        "AI engineer jobs",
    )

    assert {result.normalized_url for result in results} == {
        seed,
        "https://careers.other.test/jobs/ai",
    }
    assert robots_service.inspect.await_count == 2


@pytest.mark.asyncio
async def test_discovery_does_not_fetch_a_seed_disallowed_by_robots() -> None:
    service, link_discovery, sitemap_discovery, _ = create_service(
        config=DiscoveryConfig(),
        robots_side_effect=lambda url: create_inspection(url, ("/",)),
    )

    results = await service.discover(
        ScrapeTarget("https://example.test/", "Example"),
        "AI engineer jobs",
    )

    assert results == []
    link_discovery.discover.assert_not_awaited()
    sitemap_discovery.discover.assert_not_awaited()


@pytest.mark.asyncio
async def test_discovery_applies_result_limit_and_minimum_score() -> None:
    seed = "https://example.test/"

    async def provide_links(target: ScrapeTarget, **_: object) -> list[LinkCandidate]:
        if target.url == seed:
            return [create_candidate("/directory", "Directory")]
        if target.url.endswith("/directory"):
            return [create_candidate("/jobs/ai-engineer", "AI Engineer", target.url)]
        return []

    config = DiscoveryConfig(
        max_depth=2,
        max_urls=3,
        minimum_relevance_score=53.33,
        include_sitemaps=False,
    )
    service, link_discovery, _, _ = create_service(
        config=config,
        link_provider=provide_links,
    )

    results = await service.discover(
        ScrapeTarget(seed, "Example"),
        "AI engineer job",
    )

    assert [result.normalized_url for result in results] == [
        "https://example.test/jobs/ai-engineer"
    ]
    assert link_discovery.discover.await_count == 2
    assert results[0].discovery_depth == 2


@pytest.mark.asyncio
async def test_discovery_caps_unique_urls_in_first_seen_order() -> None:
    seed = "https://example.test/"

    async def provide_links(target: ScrapeTarget, **_: object) -> list[LinkCandidate]:
        return [
            create_candidate("/jobs/first", "First job"),
            create_candidate("/jobs/second", "Second job"),
        ]

    service, _, _, _ = create_service(
        config=DiscoveryConfig(
            max_depth=1,
            max_urls=2,
            include_sitemaps=False,
        ),
        link_provider=provide_links,
    )

    results = await service.discover(
        ScrapeTarget(seed, "Example"),
        "Find jobs",
    )

    assert {result.normalized_url for result in results} == {
        seed,
        "https://example.test/jobs/first",
    }


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"max_depth": -1}, "depth"),
        ({"max_urls": 0}, "URL count"),
        ({"minimum_relevance_score": 100.1}, "score"),
        ({"minimum_relevance_score": float("nan")}, "score"),
        ({"wait_for_selector": " "}, "selector"),
    ],
)
def test_discovery_configuration_rejects_invalid_values(
    arguments: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        DiscoveryConfig(**arguments)


def test_discovery_configuration_selects_dynamic_link_provider() -> None:
    assert (
        DiscoveryConfig(link_mode=LinkDiscoveryMode.DYNAMIC).link_mode
        is LinkDiscoveryMode.DYNAMIC
    )
