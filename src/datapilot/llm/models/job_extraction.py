import json

from pydantic import BaseModel, ConfigDict, HttpUrl, field_validator
from pydantic import ValidationError as PydanticValidationError

from datapilot.core.exceptions import (
    LLMEmptyResponseError,
    LLMInvalidJSONError,
    LLMResponseValidationError,
)
from datapilot.core.logging import get_logger

logger = get_logger(__name__)


class JobExtraction(BaseModel):
    """Validated structured data extracted from a job listing."""

    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        str_strip_whitespace=True,
    )

    job_title: str | None = None
    company_name: str | None = None
    job_location: str | None = None
    employment_type: str | None = None
    technical_skills: list[str] | None = None
    experience_requirements: str | None = None
    salary_information: str | None = None
    application_url: HttpUrl | None = None

    @field_validator(
        "job_title",
        "company_name",
        "job_location",
        "employment_type",
        "experience_requirements",
        "salary_information",
    )
    @classmethod
    def reject_blank_text(cls, value: str | None) -> str | None:
        if value is not None and not value:
            raise ValueError("Text values must not be empty.")
        return value

    @field_validator("technical_skills")
    @classmethod
    def reject_blank_skills(cls, value: list[str] | None) -> list[str] | None:
        if value is not None and any(not skill for skill in value):
            raise ValueError("Technical skills must not be empty.")
        return value


def parse_job_extraction_response(response_json: str) -> JobExtraction:
    """Parse JSON from an LLM response and validate its job extraction fields."""

    if not response_json.strip():
        logger.error("llm_response_empty")
        raise LLMEmptyResponseError("Generated response is empty.")

    try:
        data = json.loads(response_json)
    except json.JSONDecodeError:
        logger.error("llm_response_invalid_json")
        raise LLMInvalidJSONError("Generated response is not valid JSON.") from None

    try:
        return JobExtraction.model_validate(data)
    except PydanticValidationError as error:
        issues = [
            f"{'.'.join(str(part) for part in item['loc'])}: {item['type']}"
            for item in error.errors(include_input=False)
        ]
        details = "; ".join(issues)
        logger.error("llm_response_validation_failed", issues=issues)
        raise LLMResponseValidationError(
            f"Generated job data failed validation: {details}"
        ) from None
