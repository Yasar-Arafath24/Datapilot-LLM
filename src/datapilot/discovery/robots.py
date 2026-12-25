import re
from dataclasses import dataclass
from urllib.parse import urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx

from datapilot.core.exceptions import ScrapingError
from datapilot.discovery.http import DiscoveryHTTPConfig, fetch_bounded_response
from datapilot.discovery.url_normalizer import URLNormalizer


@dataclass(frozen=True, slots=True)
class RobotsPolicy:
    """Parsed robots rules and sitemap declarations for one site."""

    robots_url: str
    user_agent: str
    _parser: RobotFileParser

    def can_fetch(self, url: str) -> bool:
        """Return whether the configured crawler agent may fetch the URL."""

        return self._parser.can_fetch(self.user_agent, url)


@dataclass(frozen=True, slots=True)
class RobotsInspection:
    """Robots policy and declared sitemap URLs for a website origin."""

    policy: RobotsPolicy
    sitemap_urls: tuple[str, ...]
    status_code: int


class RobotsPolicyService:
    """Fetch robots.txt, extract sitemap declarations, and evaluate crawl rules."""

    _SITEMAP_PATTERN = re.compile(r"^\s*sitemap\s*:\s*(\S+)", re.IGNORECASE)

    def __init__(
        self,
        config: DiscoveryHTTPConfig | None = None,
        normalizer: URLNormalizer | None = None,
    ) -> None:
        self._config = config or DiscoveryHTTPConfig()
        self._normalizer = normalizer or URLNormalizer()

    async def inspect(
        self,
        site_url: str,
        client: httpx.AsyncClient | None = None,
    ) -> RobotsInspection:
        """Read robots.txt for the supplied site's origin."""

        normalized_site = self._normalizer.normalize(site_url)
        parts = urlsplit(normalized_site)
        robots_url = urlunsplit((parts.scheme, parts.netloc, "/robots.txt", "", ""))

        if client is None:
            async with httpx.AsyncClient(
                timeout=self._config.timeout_seconds,
                headers={"User-Agent": self._config.user_agent},
                follow_redirects=True,
            ) as active_client:
                return await self._inspect_with_client(
                    robots_url,
                    active_client,
                )

        return await self._inspect_with_client(robots_url, client)

    async def _inspect_with_client(
        self,
        robots_url: str,
        client: httpx.AsyncClient,
    ) -> RobotsInspection:
        response = await fetch_bounded_response(
            client,
            robots_url,
            self._config.max_response_bytes,
        )

        if response.status_code in {401, 403}:
            lines = ["User-agent: *", "Disallow: /"]
            sitemap_urls: tuple[str, ...] = ()
        elif response.status_code == 404:
            lines = []
            sitemap_urls = ()
        elif response.status_code >= 400:
            raise ScrapingError(
                f"robots.txt returned HTTP {response.status_code}: {robots_url}"
            )
        else:
            text = response.content.decode("utf-8-sig", errors="replace")
            lines = text.splitlines()
            sitemap_urls = self._extract_sitemaps(lines, response.url)

        parser = RobotFileParser()
        parser.set_url(robots_url)
        parser.parse(lines)

        return RobotsInspection(
            policy=RobotsPolicy(
                robots_url=robots_url,
                user_agent=self._config.user_agent,
                _parser=parser,
            ),
            sitemap_urls=sitemap_urls,
            status_code=response.status_code,
        )

    def _extract_sitemaps(
        self,
        lines: list[str],
        robots_url: str,
    ) -> tuple[str, ...]:
        sitemap_urls: list[str] = []
        seen: set[str] = set()

        for line in lines:
            match = self._SITEMAP_PATTERN.match(line)
            if match is None:
                continue

            try:
                sitemap_url = self._normalizer.normalize(
                    match.group(1),
                    base_url=robots_url,
                )
            except ValueError:
                continue

            if sitemap_url not in seen:
                seen.add(sitemap_url)
                sitemap_urls.append(sitemap_url)

        return tuple(sitemap_urls)
