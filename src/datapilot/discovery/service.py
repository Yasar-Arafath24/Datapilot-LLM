import math
from collections import deque
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit, urlunsplit

from datapilot.discovery.link_discovery import (
    LinkCandidate,
    LinkDiscoveryMethod,
    LinkDiscoveryMode,
    LinkDiscoveryService,
)
from datapilot.discovery.models import DiscoveryMethod, DiscoveryResult
from datapilot.discovery.relevance import URLRelevanceScorer
from datapilot.discovery.robots import RobotsInspection, RobotsPolicyService
from datapilot.discovery.sitemap import SitemapConfig, SitemapDiscoveryService
from datapilot.discovery.url_filter import URLFilter, URLFilterConfig
from datapilot.discovery.url_normalizer import URLNormalizer
from datapilot.scraping.models import ScrapeTarget


@dataclass(frozen=True, slots=True)
class DiscoveryConfig:
    """Bounds and policies for a website discovery run."""

    max_depth: int = 2
    max_urls: int = 100
    minimum_relevance_score: float = 0.0
    include_sitemaps: bool = True
    link_mode: LinkDiscoveryMode = LinkDiscoveryMode.STATIC
    wait_for_selector: str | None = None
    url_filter: URLFilterConfig = field(default_factory=URLFilterConfig)
    sitemap: SitemapConfig = field(default_factory=SitemapConfig)

    def __post_init__(self) -> None:
        if self.max_depth < 0:
            raise ValueError("Maximum discovery depth cannot be negative")
        if self.max_urls < 1:
            raise ValueError("Maximum discovery URL count must be at least 1")
        if (
            not math.isfinite(self.minimum_relevance_score)
            or not 0 <= self.minimum_relevance_score <= 100
        ):
            raise ValueError("Minimum relevance score must be between 0 and 100")
        if self.wait_for_selector is not None and not self.wait_for_selector.strip():
            raise ValueError("Wait selector cannot be empty")


class URLDiscoveryService:
    """Coordinate bounded link and sitemap discovery for one website objective."""

    def __init__(
        self,
        config: DiscoveryConfig | None = None,
        link_discovery: LinkDiscoveryService | None = None,
        url_filter: URLFilter | None = None,
        sitemap_discovery: SitemapDiscoveryService | None = None,
        robots_service: RobotsPolicyService | None = None,
        normalizer: URLNormalizer | None = None,
        scorer: URLRelevanceScorer | None = None,
    ) -> None:
        self._config = config or DiscoveryConfig()
        self._normalizer = normalizer or URLNormalizer()
        self._robots_service = robots_service or RobotsPolicyService(
            config=self._config.sitemap.http,
            normalizer=self._normalizer,
        )
        self._link_discovery = link_discovery or LinkDiscoveryService()
        self._url_filter = url_filter or URLFilter(
            config=self._config.url_filter,
            normalizer=self._normalizer,
        )
        self._sitemap_discovery = sitemap_discovery or SitemapDiscoveryService(
            config=self._config.sitemap,
            robots_service=self._robots_service,
            normalizer=self._normalizer,
        )
        self._scorer = scorer or URLRelevanceScorer()

    async def discover(
        self,
        target: ScrapeTarget,
        objective: str,
    ) -> list[DiscoveryResult]:
        """Return deduplicated, ranked URLs reachable within configured limits."""

        seed_url = self._normalizer.normalize(target.url)
        robots = await self._robots_service.inspect(seed_url)
        if not robots.policy.can_fetch(seed_url):
            return []

        discovered: dict[str, DiscoveryResult] = {}
        anchor_evidence: dict[str, list[str]] = {}
        frontier: deque[tuple[str, int]] = deque()
        seed = DiscoveryResult(
            original_url=target.url,
            normalized_url=seed_url,
            discovery_method=DiscoveryMethod.ENTRY_POINT,
        )
        discovered[seed_url] = seed
        anchor_evidence[seed_url] = []
        self._update_score(seed, objective, ())
        frontier.append((seed_url, 0))
        robots_policies = {self._origin(seed_url): robots}
        sitemap_processed = False

        while frontier and len(discovered) < self._config.max_urls:
            page_url, depth = frontier.popleft()
            if depth >= self._config.max_depth:
                continue

            page_target = ScrapeTarget(page_url, target.source_name)
            candidates = await self._link_discovery.discover(
                page_target,
                mode=self._config.link_mode,
                wait_for_selector=self._config.wait_for_selector,
            )
            await self._add_candidates(
                candidates,
                seed_url,
                depth + 1,
                objective,
                discovered,
                anchor_evidence,
                frontier,
                robots_policies,
            )

            if (
                page_url == seed_url
                and not sitemap_processed
                and self._config.include_sitemaps
            ):
                sitemap_processed = True
                sitemap_result = await self._sitemap_discovery.discover(
                    seed_url,
                    robots_inspection=robots,
                )
                sitemap_candidates = [
                    LinkCandidate(
                        source_url=source_url,
                        url=url,
                        anchor_text="",
                        method=LinkDiscoveryMethod.SITEMAP,
                    )
                    for url, source_url in zip(
                        sitemap_result.urls,
                        sitemap_result.url_sources,
                        strict=True,
                    )
                ]
                await self._add_candidates(
                    sitemap_candidates,
                    seed_url,
                    depth + 1,
                    objective,
                    discovered,
                    anchor_evidence,
                    frontier,
                    robots_policies,
                )

        return sorted(
            (
                result
                for result in discovered.values()
                if result.relevance_score >= self._config.minimum_relevance_score
            ),
            key=lambda result: (
                -result.relevance_score,
                result.discovery_depth,
                result.normalized_url,
            ),
        )

    async def _add_candidates(
        self,
        candidates: list[LinkCandidate],
        seed_url: str,
        depth: int,
        objective: str,
        discovered: dict[str, DiscoveryResult],
        anchor_evidence: dict[str, list[str]],
        frontier: deque[tuple[str, int]],
        robots_policies: dict[str, RobotsInspection],
    ) -> None:
        filtered = self._url_filter.filter(candidates, seed_url)
        for link in filtered:
            origin = self._origin(link.normalized_url)
            if origin not in robots_policies:
                robots_policies[origin] = await self._robots_service.inspect(origin)

        def can_fetch(url: str) -> bool:
            inspection = robots_policies.get(self._origin(url))
            return inspection is not None and inspection.policy.can_fetch(url)

        filtered = self._url_filter.filter(
            candidates,
            seed_url,
            robots_checker=can_fetch,
        )
        for link in filtered:
            normalized_url = link.normalized_url
            result = discovered.get(normalized_url)
            if result is None:
                if len(discovered) >= self._config.max_urls:
                    continue
                result = DiscoveryResult(
                    original_url=urljoin(
                        link.candidate.source_url,
                        link.candidate.url,
                    ),
                    normalized_url=normalized_url,
                    source_url=link.candidate.source_url,
                    discovery_method=DiscoveryMethod(link.candidate.method.value),
                    discovery_depth=depth,
                )
                discovered[normalized_url] = result
                anchor_evidence[normalized_url] = []
                frontier.append((normalized_url, depth))

            evidence = anchor_evidence[normalized_url]
            for anchor_text in link.anchor_texts:
                if anchor_text not in evidence:
                    evidence.append(anchor_text)
            result.anchor_text = " ".join(evidence) or None
            self._update_score(result, objective, tuple(evidence))

    def _update_score(
        self,
        result: DiscoveryResult,
        objective: str,
        anchor_texts: tuple[str, ...],
    ) -> None:
        score = self._scorer.score(
            result.normalized_url,
            objective,
            title=result.page_title or "",
            anchor_text=anchor_texts,
            meta_description=result.meta_description or "",
        )
        result.relevance_score = score.score
        result.relevance_explanation = list(score.explanation)

    def _origin(self, url: str) -> str:
        parsed = urlsplit(self._normalizer.normalize(url))
        hostname = parsed.hostname
        if hostname is None:
            raise ValueError("URL must include a hostname")
        if ":" in hostname:
            hostname = f"[{hostname}]"
        authority = hostname
        if parsed.port is not None:
            authority += f":{parsed.port}"
        return urlunsplit((parsed.scheme, authority, "/", "", ""))
