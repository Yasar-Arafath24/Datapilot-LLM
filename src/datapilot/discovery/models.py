from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator


class DiscoveryMethod(StrEnum):
    """Describe the mechanism that surfaced a URL."""

    ENTRY_POINT = "entry_point"
    HTML_ANCHOR = "html_anchor"
    BROWSER_RENDERED_ANCHOR = "browser_rendered_anchor"
    SITEMAP = "sitemap"
    ROBOTS_SITEMAP = "robots_sitemap"


class DiscoveryStatus(StrEnum):
    """Track the URL's progress through discovery and extraction."""

    DISCOVERED = "discovered"
    FETCHED = "fetched"
    FAILED = "failed"


class DiscoveryResult(BaseModel):
    """A validated, serializable URL discovery record with provenance."""

    model_config = ConfigDict(validate_assignment=True, extra="forbid")

    original_url: str = Field(min_length=1)
    normalized_url: str = Field(min_length=1)
    source_url: str | None = None
    discovery_method: DiscoveryMethod
    anchor_text: str | None = None
    page_title: str | None = None
    meta_description: str | None = None
    relevance_score: float = Field(default=0.0, ge=0.0, le=100.0)
    relevance_explanation: list[str] = Field(default_factory=list)
    discovery_depth: int = Field(default=0, ge=0)
    discovery_status: DiscoveryStatus = DiscoveryStatus.DISCOVERED
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("original_url", "normalized_url", "source_url")
    @classmethod
    def validate_http_url(cls, value: str | None) -> str | None:
        if value is None:
            return None

        try:
            parsed = urlsplit(value)
            hostname = parsed.hostname
            _ = parsed.port
        except ValueError as error:
            raise ValueError("URL must be a valid HTTP or HTTPS URL") from error

        if parsed.scheme not in {"http", "https"} or not hostname:
            raise ValueError("URL must be a valid HTTP or HTTPS URL")
        return value
