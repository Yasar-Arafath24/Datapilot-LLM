from datapilot.core.exceptions import DataPilotError, ScrapingError
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.models import ScrapeTarget


def execute_scrape(
    scraper: BaseScraper,
    target: ScrapeTarget,
) -> str:
    """
    Execute a scraper with application-level error handling.
    """

    try:
        content = scraper.scrape(target)

    except (TimeoutError, ConnectionError) as error:
        raise ScrapingError(f"Failed to scrape website: {target.url}") from error

    except DataPilotError:
        raise

    else:
        if not content.strip():
            raise ScrapingError(f"Scraper returned empty content: {target.url}")

        return content
