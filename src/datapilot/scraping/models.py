from urllib.parse import urlsplit


class ScrapeTarget:
    """Represents a website that DataPilot AI needs to scrape."""

    def __init__(self, url: str, source_name: str) -> None:
        self._url = self._validate_url(url)
        self._source_name = source_name.strip()

        if not self._source_name:
            raise ValueError("Source name cannot be empty")

    @staticmethod
    def _validate_url(url: str) -> str:
        """Validate and normalize a website URL."""

        cleaned_url = url.strip()
        parsed_url = urlsplit(cleaned_url)

        if parsed_url.scheme not in {"http", "https"} or not parsed_url.hostname:
            raise ValueError("A valid HTTP or HTTPS URL is required")

        return cleaned_url

    @property
    def url(self) -> str:
        return self._url

    @property
    def source_name(self) -> str:
        return self._source_name
