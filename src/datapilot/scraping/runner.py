from datapilot.core.exceptions import DataPilotError, ScrapingError
from datapilot.core.logging import get_logger
from datapilot.scraping.base import BaseScraper
from datapilot.scraping.executor import ScrapeExecutor
from datapilot.scraping.models import ScrapeTarget

logger = get_logger(__name__)


def execute_scrape(
    scraper: BaseScraper,
    target: ScrapeTarget,
    executor: ScrapeExecutor | None = None,
) -> str:
    """Execute a scraper with application-level error handling."""

    active_executor = executor or ScrapeExecutor()

    logger.info(
        "scraping_started",
        source=target.source_name,
        url=target.url,
    )

    try:
        content = active_executor.execute(scraper, target)

    except ScrapingError:
        logger.exception(
            "scraping_failed",
            source=target.source_name,
            url=target.url,
        )
        raise

    except DataPilotError:
        logger.exception(
            "scraping_application_error",
            source=target.source_name,
            url=target.url,
        )
        raise

    logger.info(
        "scraping_completed",
        source=target.source_name,
        url=target.url,
        content_length=len(content),
    )

    return content
