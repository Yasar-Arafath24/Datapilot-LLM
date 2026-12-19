
import pytest

from datapilot.scraping.models import ScrapeTarget


def test_scrape_target_creation():
    target = ScrapeTarget(
        "https://example.com",
        "Example Website",
    )

    assert target.url == "https://example.com"
    assert target.source_name == "Example Website"


def test_scrape_target_rejects_invalid_url():
    with pytest.raises(ValueError):
        ScrapeTarget("invalid-url", "Example Website")


def test_scrape_target_rejects_empty_source_name():
    with pytest.raises(ValueError):
        ScrapeTarget("https://example.com", "   ")


def test_scrape_target_url_is_read_only():
    target = ScrapeTarget(
        "https://example.com",
        "Example Website",
    )

    with pytest.raises(AttributeError):
        target.url = "https://another-example.com"
