import ipaddress
from collections.abc import Iterable
from urllib.parse import quote, urljoin, urlsplit, urlunsplit

from bs4 import BeautifulSoup


class URLNormalizer:
    """Normalize HTTP URLs without discarding resource-significant components."""

    _PATH_SAFE = "/:@-._~!$&'()*+,;=%"
    _QUERY_SAFE = "/?@:!$&'()*+,;=-._~%"

    def normalize(self, url: str, base_url: str | None = None) -> str:
        """Resolve and normalize a URL, preserving path and query semantics."""

        candidate = url.strip()
        if not candidate:
            raise ValueError("URL cannot be empty")

        try:
            resolved = urljoin(base_url, candidate) if base_url else candidate
            parsed = urlsplit(resolved)
            scheme = parsed.scheme.lower()
            hostname = parsed.hostname
            port = parsed.port
        except ValueError as error:
            raise ValueError(f"Invalid URL: {url}") from error

        if scheme not in {"http", "https"} or not hostname:
            raise ValueError("A valid HTTP or HTTPS URL is required")

        normalized_host = self._normalize_hostname(hostname)
        if ":" in normalized_host:
            normalized_host = f"[{normalized_host}]"

        userinfo, has_userinfo, _ = parsed.netloc.rpartition("@")
        authority = f"{userinfo}@" if has_userinfo else ""
        authority += normalized_host
        if port is not None and not (
            (scheme == "http" and port == 80) or (scheme == "https" and port == 443)
        ):
            authority += f":{port}"

        path = quote(parsed.path or "/", safe=self._PATH_SAFE)
        query = quote(parsed.query, safe=self._QUERY_SAFE)

        return urlunsplit((scheme, authority, path, query, ""))

    def normalize_many(
        self,
        urls: Iterable[str],
        base_url: str | None = None,
    ) -> list[str]:
        """Normalize URLs and remove duplicates while preserving first-seen order."""

        unique_urls: list[str] = []
        seen: set[str] = set()

        for url in urls:
            normalized = self.normalize(url, base_url)
            if normalized not in seen:
                seen.add(normalized)
                unique_urls.append(normalized)

        return unique_urls

    def extract_canonical_url(self, html: str, page_url: str) -> str | None:
        """Read and normalize the first declared ``rel=canonical`` URL."""

        if not html.strip():
            return None

        soup = BeautifulSoup(html, "lxml")
        for link in soup.find_all("link", href=True):
            relation = link.get("rel", [])
            relations = [relation] if isinstance(relation, str) else relation
            if not any(
                isinstance(value, str) and value.casefold() == "canonical"
                for value in relations
            ):
                continue

            href = link.get("href")
            if isinstance(href, str) and href.strip():
                return self.normalize(href, base_url=page_url)

        return None

    @staticmethod
    def _normalize_hostname(hostname: str) -> str:
        """Lowercase and IDNA-encode DNS names; compress IPv6 literals."""

        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            try:
                return hostname.encode("idna").decode("ascii").lower()
            except UnicodeError as error:
                raise ValueError("Invalid internationalized hostname") from error

        return address.compressed.lower()
