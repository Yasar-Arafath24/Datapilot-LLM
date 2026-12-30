class DataPilotError(Exception):
    """Base exception for all DataPilot AI application errors."""


class ConfigurationError(DataPilotError):
    """Raised when application configuration is invalid."""


class ExtractionError(DataPilotError):
    """Raised when structured data extraction fails."""


class LLMError(ExtractionError):
    """Base exception for language model provider failures."""


class LLMAPIError(LLMError):
    """Raised when the model API returns an unsuccessful HTTP status."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class LLMAuthenticationError(LLMAPIError):
    """Raised when the model API rejects authentication or authorization."""


class LLMRateLimitError(LLMAPIError):
    """Raised when the model API rate limit remains exceeded after retries."""


class LLMServerError(LLMAPIError):
    """Raised when the model API server remains unavailable after retries."""


class LLMRequestError(LLMAPIError):
    """Raised when the model API rejects a request."""


class LLMTimeoutError(LLMAPIError):
    """Raised when a model API request times out."""


class LLMConnectionError(LLMError):
    """Raised when a connection to the model API cannot be established."""


class LLMResponseError(LLMError):
    """Raised when a model response is empty or cannot be parsed."""


class LLMEmptyResponseError(LLMResponseError):
    """Raised when the model returns no text."""


class LLMInvalidJSONError(LLMResponseError):
    """Raised when the model response is not valid JSON."""


class LLMResponseValidationError(LLMResponseError):
    """Raised when valid JSON fails job extraction schema validation."""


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
