import pytest

from datapilot.scraping.scrapy_engine.settings import (
    build_scrapy_settings,
)


def test_build_scrapy_settings_uses_default_values() -> None:
    settings = build_scrapy_settings()

    assert settings.get("BOT_NAME") == "datapilot"
    assert settings.get("USER_AGENT") == "DataPilotAI/0.1"
    assert settings.getbool("ROBOTSTXT_OBEY") is True
    assert settings.getint("DOWNLOAD_TIMEOUT") == 30
    assert settings.getfloat("DOWNLOAD_DELAY") == 2.0
    assert settings.getint("CONCURRENT_REQUESTS") == 8
    assert settings.getint("CONCURRENT_REQUESTS_PER_DOMAIN") == 1
    assert settings.getbool("AUTOTHROTTLE_ENABLED") is True
    assert settings.getbool("REDIRECT_ENABLED") is True
    assert settings.getbool("HTTPERROR_ALLOW_ALL") is True
    assert settings.getint("DOWNLOAD_MAXSIZE") == 10 * 1024 * 1024
    assert settings.getint("RETRY_TIMES") == 2
    assert settings.get("DEFAULT_REQUEST_HEADERS")["Accept-Language"] == "en"


def test_build_scrapy_settings_accepts_custom_values() -> None:
    settings = build_scrapy_settings(
        user_agent="DataPilotAI/1.0",
        download_timeout=45,
        download_delay=3.0,
        concurrent_requests=5,
        max_response_size=4096,
    )

    assert settings.get("USER_AGENT") == "DataPilotAI/1.0"
    assert settings.getint("DOWNLOAD_TIMEOUT") == 45
    assert settings.getfloat("DOWNLOAD_DELAY") == 3.0
    assert settings.getint("CONCURRENT_REQUESTS") == 5
    assert settings.getint("DOWNLOAD_MAXSIZE") == 4096


@pytest.mark.parametrize(
    ("arguments", "expected_message"),
    [
        ({"user_agent": ""}, "User agent cannot be empty"),
        ({"download_timeout": 0}, "Download timeout must be at least 1 second"),
        ({"download_delay": -1}, "Download delay cannot be negative"),
        ({"download_delay": float("nan")}, "Download delay cannot be negative"),
        ({"concurrent_requests": 0}, "Concurrent requests must be at least 1"),
        ({"max_response_size": 0}, "Maximum response size must be at least 1 byte"),
    ],
)
def test_build_scrapy_settings_rejects_invalid_values(
    arguments: dict[str, object],
    expected_message: str,
) -> None:
    with pytest.raises(ValueError, match=expected_message):
        build_scrapy_settings(**arguments)  # type: ignore[arg-type]
