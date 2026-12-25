import xml.etree.ElementTree as ElementTree
from collections import deque
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit

import httpx

from datapilot.core.exceptions import ScrapingError
from datapilot.discovery.http import (
    DiscoveryHTTPConfig,
    fetch_bounded_response,
)
from datapilot.discovery.robots import (
    RobotsInspection,
    RobotsPolicyService,
)
from datapilot.discovery.url_normalizer import URLNormalizer


@dataclass(frozen=True, slots=True)
class SitemapConfig:
    """Limits for sitemap traversal and bounded HTTP requests."""

    max_sitemaps: int = 20
    max_urls: int = 1_000
    http: DiscoveryHTTPConfig = DiscoveryHTTPConfig()

    def __post_init__(self) -> None:
        if self.max_sitemaps < 1:
            raise ValueError("Maximum sitemap count must be at least 1")
        if self.max_urls < 1:
            raise ValueError("Maximum sitemap URL count must be at least 1")


@dataclass(frozen=True, slots=True)
class SitemapDocument:
    """Locations and kind parsed from one sitemap XML document."""

    is_index: bool
    locations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class SitemapDiscoveryResult:
    """Sitemap documents processed and unique URLs discovered."""

    sitemaps_processed: tuple[str, ...]
    urls: tuple[str, ...]
    url_sources: tuple[str, ...]
    robots: RobotsInspection


class SitemapXMLParser:
    """Parse sitemap URL sets and sitemap indexes without namespace assumptions."""

    @staticmethod
    def parse(
        content: bytes,
        max_locations: int,
    ) -> SitemapDocument:
        """Parse URL locations, limiting extracted entries per document."""

        if max_locations < 1:
            raise ValueError("Maximum sitemap locations must be at least 1")

        try:
            root = ElementTree.fromstring(content)
        except ElementTree.ParseError as error:
            raise ScrapingError("Sitemap contains invalid XML") from error

        root_name = SitemapXMLParser._local_name(root.tag)
        if root_name not in {"urlset", "sitemapindex"}:
            raise ScrapingError(f"Unsupported sitemap root element: {root_name}")

        locations = []
        for element in root.iter():
            if SitemapXMLParser._local_name(element.tag) != "loc":
                continue

            location = (element.text or "").strip()
            if location:
                locations.append(location)
                if len(locations) >= max_locations:
                    break

        return SitemapDocument(
            is_index=root_name == "sitemapindex",
            locations=tuple(locations),
        )

    @staticmethod
    def _local_name(tag: str) -> str:
        return tag.rsplit("}", 1)[-1].casefold()


class SitemapDiscoveryService:
    """Discover sitemap URLs with robots policy and explicit resource limits."""

    def __init__(
        self,
        config: SitemapConfig | None = None,
        robots_service: RobotsPolicyService | None = None,
        parser: SitemapXMLParser | None = None,
        normalizer: URLNormalizer | None = None,
    ) -> None:
        self._config = config or SitemapConfig()
        self._robots_service = robots_service or RobotsPolicyService(
            config=self._config.http,
            normalizer=normalizer,
        )
        self._parser = parser or SitemapXMLParser()
        self._normalizer = normalizer or URLNormalizer()

    async def discover(
        self,
        site_url: str,
        robots_inspection: RobotsInspection | None = None,
    ) -> SitemapDiscoveryResult:
        """Read robots declarations, traverse nested sitemap indexes, and dedupe."""

        normalized_site = self._normalizer.normalize(site_url)
        site_parts = urlsplit(normalized_site)
        site_origin = urlunsplit((site_parts.scheme, site_parts.netloc, "/", "", ""))
        seed_host = site_parts.hostname

        async with httpx.AsyncClient(
            timeout=self._config.http.timeout_seconds,
            headers={"User-Agent": self._config.http.user_agent},
            follow_redirects=True,
        ) as client:
            robots = robots_inspection or await self._robots_service.inspect(
                normalized_site,
                client,
            )
            sitemap_queue, seen_sitemaps = self._initial_sitemaps(
                robots.sitemap_urls,
                site_origin,
                seed_host,
            )
            processed_sitemaps: list[str] = []
            discovered_urls: list[str] = []
            url_sources: list[str] = []
            seen_urls: set[str] = set()

            while sitemap_queue and len(processed_sitemaps) < self._config.max_sitemaps:
                sitemap_url = sitemap_queue.popleft()
                if not robots.policy.can_fetch(sitemap_url):
                    continue

                response = await fetch_bounded_response(
                    client,
                    sitemap_url,
                    self._config.http.max_response_bytes,
                )
                if response.status_code == 404:
                    continue
                if response.status_code >= 400:
                    raise ScrapingError(
                        f"Sitemap returned HTTP {response.status_code}: {sitemap_url}"
                    )

                final_sitemap_url = self._normalizer.normalize(response.url)
                if urlsplit(final_sitemap_url).hostname != seed_host:
                    raise ScrapingError(
                        f"Sitemap redirected outside the website origin: {sitemap_url}"
                    )
                processed_sitemaps.append(final_sitemap_url)
                document = self._parser.parse(
                    response.content,
                    max_locations=max(
                        self._config.max_sitemaps,
                        self._config.max_urls - len(discovered_urls),
                    ),
                )

                if document.is_index:
                    self._enqueue_nested(
                        document.locations,
                        final_sitemap_url,
                        sitemap_queue,
                        seen_sitemaps,
                        seed_host,
                    )
                    continue

                self._collect_urls(
                    document.locations,
                    final_sitemap_url,
                    robots,
                    discovered_urls,
                    url_sources,
                    seen_urls,
                )

        return SitemapDiscoveryResult(
            sitemaps_processed=tuple(processed_sitemaps),
            urls=tuple(discovered_urls),
            url_sources=tuple(url_sources),
            robots=robots,
        )

    def _initial_sitemaps(
        self,
        declared_sitemaps: tuple[str, ...],
        site_origin: str,
        seed_host: str | None,
    ) -> tuple[deque[str], set[str]]:
        candidates = declared_sitemaps or (
            self._normalizer.normalize("/sitemap.xml", base_url=site_origin),
        )
        queue: deque[str] = deque()
        seen: set[str] = set()

        for candidate in candidates:
            self._queue_sitemap(candidate, site_origin, seed_host, queue, seen)
            if len(seen) >= self._config.max_sitemaps:
                break

        return queue, seen

    def _enqueue_nested(
        self,
        locations: tuple[str, ...],
        source_sitemap: str,
        queue: deque[str],
        seen: set[str],
        seed_host: str | None,
    ) -> None:
        for location in locations:
            self._queue_sitemap(
                location,
                source_sitemap,
                seed_host,
                queue,
                seen,
            )
            if len(seen) >= self._config.max_sitemaps:
                break

    def _queue_sitemap(
        self,
        sitemap_url: str,
        base_url: str,
        seed_host: str | None,
        queue: deque[str],
        seen: set[str],
    ) -> None:
        try:
            normalized = self._normalizer.normalize(sitemap_url, base_url=base_url)
        except ValueError:
            return

        host = urlsplit(normalized).hostname
        if host is None or seed_host is None:
            return
        if host != seed_host:
            return
        if normalized not in seen and len(seen) < self._config.max_sitemaps:
            seen.add(normalized)
            queue.append(normalized)

    def _collect_urls(
        self,
        locations: tuple[str, ...],
        source_sitemap: str,
        robots: RobotsInspection,
        discovered_urls: list[str],
        url_sources: list[str],
        seen_urls: set[str],
    ) -> None:
        for location in locations:
            if len(discovered_urls) >= self._config.max_urls:
                return

            try:
                normalized = self._normalizer.normalize(
                    location,
                    base_url=source_sitemap,
                )
            except ValueError:
                continue

            host = urlsplit(normalized).hostname
            robots_host = urlsplit(robots.policy.robots_url).hostname
            if normalized in seen_urls:
                continue
            if host == robots_host and not robots.policy.can_fetch(normalized):
                continue

            seen_urls.add(normalized)
            discovered_urls.append(normalized)
            url_sources.append(source_sitemap)
