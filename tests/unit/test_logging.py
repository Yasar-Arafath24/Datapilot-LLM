import json
import logging

import pytest

from datapilot.core.logging import configure_logging, get_logger


def test_configure_logging_accepts_valid_level() -> None:
    configure_logging("INFO")

    assert logging.getLogger().level == logging.INFO


def test_configure_logging_rejects_invalid_level() -> None:
    with pytest.raises(ValueError, match="Invalid logging level"):
        configure_logging("INVALID")


def test_logger_returns_structured_json(caplog) -> None:
    configure_logging("INFO")

    logger = get_logger("datapilot.test")

    with caplog.at_level(logging.INFO):
        logger.info(
            "scraping_started",
            source="example.com",
        )

    matching_records = [
        record for record in caplog.records if record.name == "datapilot.test"
    ]

    assert matching_records

    log_data = json.loads(matching_records[0].message)

    assert log_data["event"] == "scraping_started"
    assert log_data["source"] == "example.com"
    assert log_data["level"] == "info"
    assert "timestamp" in log_data
