import pytest

from datapilot.scraping.base import BaseScraper
from datapilot.scraping.executor import ScrapeExecutor
from datapilot.scraping.models import ScrapeTarget
from datapilot.services.scraping_service import ScrapingService


class StaticTestScraper(BaseScraper):
    def scrape(self, target: ScrapeTarget) -> str:
        return "Static website content"


class DynamicTestScraper(BaseScraper):
    def scrape(self, target: ScrapeTarget) -> str:
        return "Dynamic website content"


def test_constructor_injects_scraper() -> None:
    scraper = StaticTestScraper()
    service = ScrapingService(scraper)

    target = ScrapeTarget(
        "https://example.com",
        "Example",
    )

    result = service.scrape(target)

    assert result == "Static website content"


def test_service_accepts_different_scraper() -> None:
    scraper = DynamicTestScraper()
    service = ScrapingService(scraper)

    target = ScrapeTarget(
        "https://example.com",
        "Example",
    )

    result = service.scrape(target)

    assert result == "Dynamic website content"


def test_service_accepts_injected_executor() -> None:
    scraper = StaticTestScraper()
    executor = ScrapeExecutor()
    service = ScrapingService(
        scraper=scraper,
        executor=executor,
    )

    assert service._executor is executor


@pytest.mark.asyncio
async def test_service_scrapes_multiple_targets() -> None:
    scraper = StaticTestScraper()
    service = ScrapingService(
        scraper=scraper,
        max_concurrency=2,
    )

    targets = [
        ScrapeTarget("https://example.com", "Example"),
        ScrapeTarget("https://example.org", "Example Org"),
    ]

    results = await service.scrape_many(targets)

    assert results == [
        "Static website content",
        "Static website content",
    ]


@pytest.mark.asyncio
async def test_service_uses_injected_executor_for_multiple_scrapes() -> None:
    scraper = StaticTestScraper()
    executor = ScrapeExecutor()

    service = ScrapingService(
        scraper=scraper,
        executor=executor,
        max_concurrency=2,
    )

    targets = [
        ScrapeTarget("https://example.com", "Example"),
        ScrapeTarget("https://example.org", "Example Org"),
    ]

    results = await service.scrape_many(targets)

    assert len(results) == 2
    assert results == [
        "Static website content",
        "Static website content",
    ]


def test_service_rejects_invalid_concurrency() -> None:
    with pytest.raises(ValueError, match="max_concurrency"):
        ScrapingService(
            scraper=StaticTestScraper(),
            max_concurrency=0,
        )


def test_service_rejects_invalid_scrape_timeout() -> None:
    with pytest.raises(ValueError, match="scrape_timeout"):
        ScrapingService(
            scraper=StaticTestScraper(),
            scrape_timeout=0,
        )


def test_service_accepts_disabled_scrape_timeout() -> None:
    service = ScrapingService(
        scraper=StaticTestScraper(),
        scrape_timeout=None,
    )

    assert service._scrape_timeout is None
