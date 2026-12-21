class DataPilotError(Exception):
    """Base exception for all DataPilot AI application errors."""


class ConfigurationError(DataPilotError):
    """Raised when application configuration is invalid."""


class ExtractionError(DataPilotError):
    """Raised when structured data extraction fails."""


class ValidationError(DataPilotError):
    """Raised when extracted data fails validation."""


class DatabaseError(DataPilotError):
    """Raised when a database operation fails."""


class ScrapingError(DataPilotError):
    """Raised when a web scraping operation fails."""


class ScrapingTimeoutError(ScrapingError):
    """Raised when a scraping operation exceeds its execution timeout."""


class EmptyScrapeContentError(ScrapingError):
    """Raised when a scraper returns empty content."""
