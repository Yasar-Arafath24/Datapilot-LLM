import math
from dataclasses import dataclass

import httpx

from datapilot.core.exceptions import ScrapingError, ScrapingTimeoutError


@dataclass(frozen=True, slots=True)
class DiscoveryHTTPConfig:
    """Conservative HTTP limits for robots and sitemap requests."""

    timeout_seconds: float = 10.0
    max_response_bytes: int = 5 * 1024 * 1024
    user_agent: str = "DataPilotAI/0.1"

    def __post_init__(self) -> None:
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError("HTTP timeout must be a positive finite number")
        if self.max_response_bytes < 1:
            raise ValueError("Maximum response size must be at least 1 byte")
        if not self.user_agent.strip():
            raise ValueError("User agent cannot be empty")


@dataclass(frozen=True, slots=True)
class BoundedHTTPResponse:
    """A downloaded response whose body is bounded by the discovery config."""

    status_code: int
    url: str
    content: bytes


async def fetch_bounded_response(
    client: httpx.AsyncClient,
    url: str,
    max_response_bytes: int,
) -> BoundedHTTPResponse:
    """Stream a response while enforcing a decoded-body size limit."""

    try:
        async with client.stream("GET", url) as response:
            content_length = response.headers.get("content-length")
            if content_length is not None:
                try:
                    if int(content_length) > max_response_bytes:
                        raise ScrapingError(
                            f"Response exceeds {max_response_bytes} bytes: {url}"
                        )
                except ValueError:
                    pass

            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > max_response_bytes:
                    raise ScrapingError(
                        f"Response exceeds {max_response_bytes} bytes: {url}"
                    )
                body.extend(chunk)

            return BoundedHTTPResponse(
                status_code=response.status_code,
                url=str(response.url),
                content=bytes(body),
            )
    except httpx.TimeoutException as error:
        raise ScrapingTimeoutError(
            f"Timed out fetching discovery resource: {url}"
        ) from error
    except httpx.HTTPError as error:
        raise ScrapingError(f"Failed to fetch discovery resource: {url}") from error
