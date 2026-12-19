
import pytest

from datapilot.scraping.base import BaseScraper
from datapilot.scraping.models import ScrapeTarget


class StaticTestScraper(BaseScraper):
    """Test implementation representing a static HTML scraper."""

    def scrape(self, target: ScrapeTarget) -> str:
        return f"Static content from {target.url}"


class DynamicTestScraper(BaseScraper):
    """Test implementation representing a dynamic browser scraper."""

    def scrape(self, target: ScrapeTarget) -> str:
        return f"Dynamic content from {target.url}"


def test_static_scraper_inheritance():
    scraper = StaticTestScraper()

    assert isinstance(scraper, BaseScraper)


def test_dynamic_scraper_inheritance():
    scraper = DynamicTestScraper()

    assert isinstance(scraper, BaseScraper)


def test_polymorphism():
    target = ScrapeTarget(
        "https://example.com",
        "Example Website",
    )

    scrapers: list[BaseScraper] = [
        StaticTestScraper(),
        DynamicTestScraper(),
    ]

    results = [scraper.scrape(target) for scraper in scrapers]

    assert results == [
        "Static content from https://example.com",
        "Dynamic content from https://example.com",
    ]


def test_abstract_class_cannot_be_instantiated():
    with pytest.raises(TypeError):
        BaseScraper()
