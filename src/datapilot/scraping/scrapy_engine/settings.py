import math

from scrapy.settings import Settings


def build_scrapy_settings(
    user_agent: str = "DataPilotAI/0.1",
    download_timeout: int = 30,
    download_delay: float = 2.0,
    concurrent_requests: int = 8,
    max_response_size: int = 10 * 1024 * 1024,
) -> Settings:
    """Build centralized settings for the DataPilot Scrapy engine."""

    if not user_agent.strip():
        raise ValueError("User agent cannot be empty")

    if download_timeout < 1:
        raise ValueError("Download timeout must be at least 1 second")

    if not math.isfinite(download_delay) or download_delay < 0:
        raise ValueError("Download delay cannot be negative")

    if concurrent_requests < 1:
        raise ValueError("Concurrent requests must be at least 1")

    if max_response_size < 1:
        raise ValueError("Maximum response size must be at least 1 byte")

    settings = Settings()

    settings.setdict(
        {
            "BOT_NAME": "datapilot",
            "USER_AGENT": user_agent,
            "ROBOTSTXT_OBEY": True,
            "DOWNLOAD_TIMEOUT": download_timeout,
            "DOWNLOAD_DELAY": download_delay,
            "CONCURRENT_REQUESTS": concurrent_requests,
            "CONCURRENT_REQUESTS_PER_DOMAIN": 1,
            "DOWNLOAD_WARNSIZE": min(max_response_size, 5 * 1024 * 1024),
            "DOWNLOAD_MAXSIZE": max_response_size,
            "AUTOTHROTTLE_ENABLED": True,
            "AUTOTHROTTLE_START_DELAY": download_delay,
            "AUTOTHROTTLE_MAX_DELAY": 60.0,
            "AUTOTHROTTLE_TARGET_CONCURRENCY": 1.0,
            "RETRY_ENABLED": True,
            "RETRY_TIMES": 2,
            "RETRY_HTTP_CODES": [408, 429, 500, 502, 503, 504, 522, 524],
            "REDIRECT_ENABLED": True,
            "HTTPERROR_ALLOW_ALL": True,
            "DEFAULT_REQUEST_HEADERS": {
                "Accept": (
                    "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"
                ),
                "Accept-Language": "en",
            },
            "TELNETCONSOLE_ENABLED": False,
            "LOG_LEVEL": "INFO",
        },
        priority="project",
    )

    return settings
