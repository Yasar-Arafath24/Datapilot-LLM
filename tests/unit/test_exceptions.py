from datapilot.core.exceptions import (
    ConfigurationError,
    DatabaseError,
    DataPilotError,
    ExtractionError,
    ScrapingError,
    ValidationError,
)


def test_all_custom_exceptions_inherit_from_base():
    exceptions = [
        ConfigurationError,
        ExtractionError,
        ValidationError,
        DatabaseError,
        ScrapingError,
    ]

    for exception in exceptions:
        assert issubclass(exception, DataPilotError)


def test_scraping_error_can_be_raised():
    try:
        raise ScrapingError("Website extraction failed")

    except DataPilotError as error:
        assert str(error) == "Website extraction failed"
