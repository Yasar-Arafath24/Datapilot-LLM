import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urlsplit

from datapilot.discovery.link_discovery import LinkCandidate
from datapilot.discovery.url_normalizer import URLNormalizer

_DEFAULT_EXCLUDED_EXTENSIONS = (
    ".css",
    ".gif",
    ".ico",
    ".jpeg",
    ".jpg",
    ".js",
    ".mp3",
    ".mp4",
    ".otf",
    ".png",
    ".svg",
    ".ttf",
    ".webm",
    ".webp",
    ".woff",
    ".woff2",
    ".zip",
)


@dataclass(frozen=True, slots=True)
class URLFilterConfig:
    """Domain, path, and file policies for discovered URL candidates."""

    internal_only: bool = True
    allowed_domains: tuple[str, ...] = ()
    disallowed_domains: tuple[str, ...] = ()
    excluded_url_patterns: tuple[str, ...] = ()
    excluded_extensions: tuple[str, ...] = _DEFAULT_EXCLUDED_EXTENSIONS


@dataclass(frozen=True, slots=True)
class FilteredLink:
    """A surviving link with its normalized identity and observed anchor texts."""

    candidate: LinkCandidate
    normalized_url: str
    anchor_texts: tuple[str, ...]


class URLFilter:
    """Apply deterministic URL, domain, extension, and robots policies."""

    def __init__(
        self,
        config: URLFilterConfig | None = None,
        normalizer: URLNormalizer | None = None,
        robots_checker: Callable[[str], bool] | None = None,
    ) -> None:
        self._config = config or URLFilterConfig()
        self._normalizer = normalizer or URLNormalizer()
        self._robots_checker = robots_checker
        self._allowed_domains = self._normalize_domains(
            self._config.allowed_domains,
            "allowed",
        )
        self._disallowed_domains = self._normalize_domains(
            self._config.disallowed_domains,
            "disallowed",
        )
        self._excluded_extensions = self._normalize_extensions(
            self._config.excluded_extensions
        )
        try:
            self._excluded_patterns = tuple(
                re.compile(pattern, re.IGNORECASE)
                for pattern in self._config.excluded_url_patterns
            )
        except re.error as error:
            raise ValueError(f"Invalid excluded URL pattern: {error}") from error

    def filter(
        self,
        candidates: Iterable[LinkCandidate],
        seed_url: str,
        robots_checker: Callable[[str], bool] | None = None,
    ) -> list[FilteredLink]:
        """Return allowed URLs once each, retaining anchor evidence in input order."""

        normalized_seed = self._normalizer.normalize(seed_url)
        seed_host = urlsplit(normalized_seed).hostname
        if seed_host is None:
            raise ValueError("Seed URL must include a hostname")
        accepted: dict[str, tuple[LinkCandidate, list[str]]] = {}
        for candidate in candidates:
            try:
                normalized_url = self._normalizer.normalize(
                    candidate.url,
                    base_url=candidate.source_url,
                )
            except ValueError:
                continue

            parsed = urlsplit(normalized_url)
            host = parsed.hostname
            if host is None or not self._domain_is_allowed(host, seed_host):
                continue
            if self._matches_domain(host, self._disallowed_domains):
                continue
            if parsed.path.casefold().endswith(self._excluded_extensions):
                continue
            if any(
                pattern.search(normalized_url) for pattern in self._excluded_patterns
            ):
                continue
            if self._robots_checker is not None and not self._robots_checker(
                normalized_url
            ):
                continue
            if (
                robots_checker is not None
                and robots_checker is not self._robots_checker
                and not robots_checker(normalized_url)
            ):
                continue

            existing = accepted.get(normalized_url)
            if existing is None:
                texts = [candidate.anchor_text] if candidate.anchor_text else []
                accepted[normalized_url] = (candidate, texts)
            elif candidate.anchor_text and candidate.anchor_text not in existing[1]:
                existing[1].append(candidate.anchor_text)

        return [
            FilteredLink(
                candidate=candidate,
                normalized_url=normalized_url,
                anchor_texts=tuple(anchor_texts),
            )
            for normalized_url, (candidate, anchor_texts) in accepted.items()
        ]

    def _domain_is_allowed(self, host: str, seed_host: str) -> bool:
        configured_allowed = self._matches_domain(host, self._allowed_domains)
        if self._config.allowed_domains:
            return configured_allowed or (
                self._config.internal_only and host == seed_host
            )
        return not self._config.internal_only or host == seed_host

    @staticmethod
    def _matches_domain(host: str, domains: tuple[str, ...]) -> bool:
        return any(host == domain or host.endswith(f".{domain}") for domain in domains)

    @staticmethod
    def _normalize_domains(domains: tuple[str, ...], label: str) -> tuple[str, ...]:
        normalized = []
        for domain in domains:
            candidate = domain.strip().rstrip(".")
            if not candidate or "/" in candidate or ":" in candidate:
                raise ValueError(f"Invalid {label} domain: {domain!r}")
            try:
                normalized.append(candidate.encode("idna").decode("ascii").lower())
            except UnicodeError as error:
                raise ValueError(f"Invalid {label} domain: {domain!r}") from error
        return tuple(normalized)

    @staticmethod
    def _normalize_extensions(extensions: tuple[str, ...]) -> tuple[str, ...]:
        normalized = []
        for extension in extensions:
            candidate = extension.strip().casefold()
            if not candidate.startswith(".") or candidate == "." or "/" in candidate:
                raise ValueError(f"Invalid excluded file extension: {extension!r}")
            normalized.append(candidate)
        return tuple(normalized)
