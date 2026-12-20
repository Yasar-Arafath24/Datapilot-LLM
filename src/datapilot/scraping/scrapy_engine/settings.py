from scrapy.settings import Settings


def build_scrapy_settings(
    user_agent: str = "DataPilotAI/0.1",
    download_timeout: int = 30,
    download_delay: float = 2.0,
    concurrent_requests: int = 8,
) -> Settings:
    """Build centralized settings for the DataPilot Scrapy engine."""

    if not user_agent.strip():
        raise ValueError("User agent cannot be empty")

    if download_timeout < 1:
        raise ValueError("Download timeout must be at least 1 second")

    if download_delay < 0:
        raise ValueError("Download delay cannot be negative")

    if concurrent_requests < 1:
        raise ValueError("Concurrent requests must be at least 1")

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
            "AUTOTHROTTLE_ENABLED": True,
            "AUTOTHROTTLE_START_DELAY": download_delay,
            "AUTOTHROTTLE_MAX_DELAY": 60.0,
            "AUTOTHROTTLE_TARGET_CONCURRENCY": 1.0,
            "RETRY_ENABLED": True,
            "RETRY_TIMES": 2,
            "TELNETCONSOLE_ENABLED": False,
            "LOG_LEVEL": "INFO",
        },
        priority="project",
    )

    return settings
