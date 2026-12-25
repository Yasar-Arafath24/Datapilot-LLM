from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit

import pytest

from datapilot.core.exceptions import ScrapingError
from datapilot.discovery.http import DiscoveryHTTPConfig
from datapilot.discovery.sitemap import (
    SitemapConfig,
    SitemapDiscoveryService,
)


class SitemapWebsiteHandler(BaseHTTPRequestHandler):
    """Serve local robots policies and nested sitemap fixtures."""

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        user_agent = self.headers.get("User-Agent", "")
        if path == "/robots.txt" and user_agent == "DataPilotAI/NoRobots":
            responses = {"/robots.txt": (404, b"")}
        elif path == "/robots.txt" and user_agent == "DataPilotAI/Broken":
            responses = {
                "/robots.txt": (
                    200,
                    b"User-agent: *\nSitemap: /sitemaps/broken.xml\n",
                ),
                "/sitemaps/broken.xml": (200, b"<urlset><url>"),
            }
        elif path == "/robots.txt" and user_agent == "DataPilotAI/Large":
            responses = {
                "/robots.txt": (
                    200,
                    b"User-agent: *\nSitemap: /sitemaps/large.xml\n",
                ),
                "/sitemaps/large.xml": (
                    200,
                    b"<urlset>" + b" " * 2048 + b"</urlset>",
                ),
            }
        else:
            responses = {
                "/robots.txt": (
                    200,
                    b"User-agent: *\n"
                    b"Disallow: /private\n"
                    b"Sitemap: /sitemaps/index.xml\n",
                ),
                "/sitemaps/index.xml": (
                    200,
                    b"""
                        <sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                            <sitemap><loc>/sitemaps/jobs.xml</loc></sitemap>
                            <sitemap><loc>/sitemaps/nested.xml</loc></sitemap>
                        </sitemapindex>
                    """,
                ),
                "/sitemaps/jobs.xml": (
                    200,
                    b"""
                        <urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
                            <url><loc>/jobs/ai?team=ml#summary</loc></url>
                            <url><loc>/jobs/ai?team=ml</loc></url>
                            <url><loc>/private/internal-role</loc></url>
                        </urlset>
                    """,
                ),
                "/sitemaps/nested.xml": (
                    200,
                    b"""
                        <sitemapindex>
                            <sitemap><loc>/sitemaps/teams.xml</loc></sitemap>
                        </sitemapindex>
                    """,
                ),
                "/sitemaps/teams.xml": (
                    200,
                    b"""
                        <urlset>
                            <url><loc>/careers/ai-team</loc></url>
                        </urlset>
                    """,
                ),
                "/sitemaps/broken.xml": (200, b"<urlset><url>"),
                "/sitemaps/large.xml": (
                    200,
                    b"<urlset>" + b" " * 2048 + b"</urlset>",
                ),
            }
        status, content = responses.get(path, (404, b""))
        self.send_response(status)
        self.send_header("Content-Type", "application/xml")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        """Keep local server request logs out of the test output."""


@pytest.fixture
def sitemap_website() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), SitemapWebsiteHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.asyncio
async def test_sitemap_discovery_follows_nested_indexes_and_robots(
    sitemap_website: str,
) -> None:
    result = await SitemapDiscoveryService().discover(sitemap_website)

    assert len(result.sitemaps_processed) == 4
    assert result.urls == (
        sitemap_website + "jobs/ai?team=ml",
        sitemap_website + "careers/ai-team",
    )
    assert result.url_sources == (
        sitemap_website + "sitemaps/jobs.xml",
        sitemap_website + "sitemaps/teams.xml",
    )
    assert result.robots.policy.can_fetch(sitemap_website + "private/job") is False


@pytest.mark.asyncio
async def test_sitemap_discovery_respects_sitemap_and_url_limits(
    sitemap_website: str,
) -> None:
    service = SitemapDiscoveryService(SitemapConfig(max_sitemaps=2, max_urls=1))

    result = await service.discover(sitemap_website)

    assert len(result.sitemaps_processed) <= 2
    assert len(result.urls) == 1


@pytest.mark.asyncio
async def test_sitemap_discovery_reports_invalid_xml(
    sitemap_website: str,
) -> None:
    service = SitemapDiscoveryService(
        SitemapConfig(http=DiscoveryHTTPConfig(user_agent="DataPilotAI/Broken"))
    )
    with pytest.raises(ScrapingError, match="invalid XML"):
        await service.discover(sitemap_website + "sitemaps/broken.xml")


@pytest.mark.asyncio
async def test_sitemap_discovery_uses_default_path_when_robots_is_missing(
    sitemap_website: str,
) -> None:
    service = SitemapDiscoveryService(
        SitemapConfig(http=DiscoveryHTTPConfig(user_agent="DataPilotAI/NoRobots"))
    )

    result = await service.discover(sitemap_website)

    assert result.robots.status_code == 404
    assert result.urls == ()


@pytest.mark.asyncio
async def test_sitemap_discovery_enforces_response_size_limit(
    sitemap_website: str,
) -> None:
    config = SitemapConfig(
        http=DiscoveryHTTPConfig(
            max_response_bytes=1024,
            user_agent="DataPilotAI/Large",
        )
    )
    service = SitemapDiscoveryService(config=config)

    with pytest.raises(ScrapingError, match="exceeds 1024 bytes"):
        await service.discover(sitemap_website)
