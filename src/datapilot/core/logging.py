import logging
import sys

import structlog


def configure_logging(log_level: str = "INFO") -> None:
    """Configure centralized structured logging."""

    normalized_level = log_level.upper()
    available_levels = logging.getLevelNamesMapping()

    if normalized_level not in available_levels:
        raise ValueError(f"Invalid logging level: {log_level}")

    numeric_level = available_levels[normalized_level]

    root_logger = logging.getLogger()
    root_logger.setLevel(numeric_level)

    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=numeric_level,
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(
                fmt="iso",
                utc=True,
            ),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structured application logger."""

    return structlog.get_logger(name)
