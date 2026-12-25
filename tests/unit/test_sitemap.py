import httpx
import pytest

from datapilot.core.exceptions import ScrapingError
from datapilot.discovery.http import DiscoveryHTTPConfig
from datapilot.discovery.robots import RobotsPolicyService
from datapilot.discovery.sitemap import (
    SitemapConfig,
    SitemapXMLParser,
)


def test_sitemap_parser_reads_namespaced_urlset_locations() -> None:
    document = SitemapXMLParser.parse(
        b"""
            <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                <url><loc>https://example.com/jobs/ai</loc></url>
                <url><loc>https://example.com/careers</loc></url>
            </urlset>
        """,
        max_locations=10,
    )

    assert document.is_index is False
    assert document.locations == (
        "https://example.com/jobs/ai",
        "https://example.com/careers",
    )


def test_sitemap_parser_reads_index_locations_with_limit() -> None:
    document = SitemapXMLParser.parse(
        b"""
            <sitemapindex>
                <sitemap><loc>https://example.com/first.xml</loc></sitemap>
                <sitemap><loc>https://example.com/second.xml</loc></sitemap>
            </sitemapindex>
        """,
        max_locations=1,
    )

    assert document.is_index is True
    assert document.locations == ("https://example.com/first.xml",)


def test_sitemap_parser_reports_invalid_xml_with_cause() -> None:
    with pytest.raises(ScrapingError, match="invalid XML") as raised:
        SitemapXMLParser.parse(b"<urlset><url>", max_locations=5)

    assert raised.value.__cause__ is not None


def test_sitemap_parser_rejects_unsupported_root() -> None:
    with pytest.raises(ScrapingError, match="Unsupported sitemap root"):
        SitemapXMLParser.parse(b"<html></html>", max_locations=5)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"max_sitemaps": 0}, "Maximum sitemap count"),
        ({"max_urls": 0}, "Maximum sitemap URL count"),
    ],
)
def test_sitemap_configuration_rejects_invalid_values(
    arguments: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        SitemapConfig(**arguments)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"timeout_seconds": 0}, "HTTP timeout"),
        ({"max_response_bytes": 0}, "Maximum response size"),
        ({"user_agent": ""}, "User agent"),
    ],
)
def test_discovery_http_configuration_rejects_invalid_values(
    arguments: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        DiscoveryHTTPConfig(**arguments)


@pytest.mark.asyncio
async def test_robots_service_extracts_sitemaps_and_enforces_rules() -> None:
    body = (
        b"User-agent: *\n"
        b"Disallow: /private\n"
        b"Sitemap: /sitemaps/main.xml\n"
        b"sItEmAp: https://example.com/sitemaps/main.xml\n"
    )

    def handler(request: httpx.Request) -> httpx.Response:
        assert str(request.url) == "https://example.com/robots.txt"
        return httpx.Response(200, content=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        inspection = await RobotsPolicyService().inspect(
            "https://example.com/company/careers",
            client=client,
        )

    assert inspection.sitemap_urls == ("https://example.com/sitemaps/main.xml",)
    assert inspection.policy.can_fetch("https://example.com/jobs/ai") is True
    assert inspection.policy.can_fetch("https://example.com/private/jobs") is False


@pytest.mark.asyncio
async def test_robots_service_treats_missing_file_as_allow_all() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(404))
    ) as client:
        inspection = await RobotsPolicyService().inspect(
            "https://example.com/",
            client=client,
        )

    assert inspection.sitemap_urls == ()
    assert inspection.policy.can_fetch("https://example.com/jobs") is True


@pytest.mark.asyncio
async def test_robots_service_fails_closed_for_forbidden_file() -> None:
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda request: httpx.Response(403))
    ) as client:
        inspection = await RobotsPolicyService().inspect(
            "https://example.com/",
            client=client,
        )

    assert inspection.policy.can_fetch("https://example.com/jobs") is False


@pytest.mark.asyncio
async def test_robots_service_rejects_oversized_body() -> None:
    config = DiscoveryHTTPConfig(max_response_bytes=16)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(
            lambda request: httpx.Response(200, content=b"x" * 17)
        )
    ) as client:
        with pytest.raises(ScrapingError, match="exceeds 16 bytes"):
            await RobotsPolicyService(config=config).inspect(
                "https://example.com/",
                client=client,
            )
