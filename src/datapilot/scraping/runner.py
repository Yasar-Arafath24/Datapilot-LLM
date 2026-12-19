from datapilot.core.exceptions import DataPilotError, ScrapingError
from datapilot.core.logging import get_logger
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.models import ScrapeTarget

logger = get_logger(__name__)


def execute_scrape(
    scraper: BaseScraper,
    target: ScrapeTarget,
) -> str:
    """Execute a scraper with application-level error handling."""

    logger.info(
        "scraping_started",
        source=target.source_name,
        url=target.url,
    )

    try:
        content = scraper.scrape(target)

    except (TimeoutError, ConnectionError) as error:
        logger.exception(
            "scraping_failed",
            source=target.source_name,
            url=target.url,
        )

        raise ScrapingError(f"Failed to scrape website: {target.url}") from error

    except DataPilotError:
        logger.exception(
            "scraping_application_error",
            source=target.source_name,
            url=target.url,
        )
        raise

    if not content.strip():
        logger.error(
            "scraping_empty_content",
            source=target.source_name,
            url=target.url,
        )

        raise ScrapingError(f"Scraper returned empty content: {target.url}")

    logger.info(
        "scraping_completed",
        source=target.source_name,
        url=target.url,
        content_length=len(content),
    )

    return content
