from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import urlsplit

import pytest

from datapilot.discovery.http import DiscoveryHTTPConfig
from datapilot.discovery.link_discovery import (
    LinkDiscoveryService,
    ScrapyHTMLLinkProvider,
)
from datapilot.discovery.service import DiscoveryConfig, URLDiscoveryService
from datapilot.discovery.sitemap import SitemapConfig
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.scrapy_engine.runner import ScrapyEngineRunner


class DiscoveryWebsiteHandler(BaseHTTPRequestHandler):
    """Serve local HTML, robots, and sitemap documents for pipeline tests."""

    def do_GET(self) -> None:
        host = self.headers.get("Host", "127.0.0.1")
        origin = f"http://{host}"
        path = urlsplit(self.path).path

        if path == "/robots.txt":
            content = (
                f"User-agent: *\nAllow: /\nSitemap: {origin}/sitemap.xml\n"
            ).encode()
            content_type = "text/plain"
        elif path == "/sitemap.xml":
            content = (
                "<urlset>"
                f"<url><loc>{origin}/jobs/sitemap-engineer?region=us</loc></url>"
                "</urlset>"
            ).encode()
            content_type = "application/xml"
        else:
            content = (
                b"<html><head><title>Local Careers</title></head><body>"
                b'<a href="/careers">Careers</a>'
                b'<a href="/jobs/ai-engineer?team=ml#requirements">'
                b"AI Engineer Jobs</a>"
                b'<a href="https://outside.test/jobs">External Jobs</a>'
                b"</body></html>"
            )
            content_type = "text/html; charset=utf-8"

        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        """Keep local server logs out of test output."""


@pytest.fixture
def discovery_website() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), DiscoveryWebsiteHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.mark.asyncio
async def test_discovery_pipeline_combines_local_links_and_sitemap(
    discovery_website: str,
) -> None:
    runner_factory = lambda: ScrapyEngineRunner(  # noqa: E731
        download_timeout=5,
        download_delay=0,
        concurrent_requests=1,
        execution_timeout=30,
    )
    link_discovery = LinkDiscoveryService(
        static_provider=ScrapyHTMLLinkProvider(runner_factory=runner_factory)
    )
    config = DiscoveryConfig(
        max_depth=1,
        max_urls=10,
        sitemap=SitemapConfig(
            http=DiscoveryHTTPConfig(timeout_seconds=5),
        ),
    )
    service = URLDiscoveryService(config=config, link_discovery=link_discovery)

    results = await service.discover(
        ScrapeTarget(discovery_website, "Local discovery site"),
        "Find AI engineer jobs",
    )

    by_url = {result.normalized_url: result for result in results}
    assert set(by_url) == {
        discovery_website,
        discovery_website + "careers",
        discovery_website + "jobs/ai-engineer?team=ml",
        discovery_website + "jobs/sitemap-engineer?region=us",
    }
    assert by_url[discovery_website + "jobs/ai-engineer?team=ml"].original_url.endswith(
        "#requirements"
    )
    assert (
        by_url[discovery_website + "jobs/sitemap-engineer?region=us"].source_url
        == discovery_website + "sitemap.xml"
    )
    assert all(result.discovery_depth <= 1 for result in results)
