import json

import pytest
from pydantic import ValidationError

from datapilot.core.exceptions import LLMInvalidJSONError, LLMResponseValidationError
from datapilot.llm.models import JobExtraction, parse_job_extraction_response

VALID_JOB_DATA = {
    "job_title": "Python Developer",
    "company_name": "ABC Technologies",
    "job_location": "Chennai, India",
    "employment_type": "Full-time",
    "technical_skills": ["Python", "SQL", "REST APIs"],
    "experience_requirements": "1-2 years",
    "salary_information": None,
    "application_url": "https://example.com/jobs/python-developer",
}


def test_parse_valid_job_extraction_json() -> None:
    job = parse_job_extraction_response(json.dumps(VALID_JOB_DATA))

    assert job.job_title == "Python Developer"
    assert job.company_name == "ABC Technologies"
    assert job.technical_skills == ["Python", "SQL", "REST APIs"]
    assert str(job.application_url) == ("https://example.com/jobs/python-developer")


def test_job_extraction_defaults_missing_optional_fields_to_none() -> None:
    job = JobExtraction.model_validate({"job_title": "Python Developer"})

    assert job.job_title == "Python Developer"
    assert job.company_name is None
    assert job.technical_skills is None
    assert job.application_url is None


@pytest.mark.parametrize(
    "field_value",
    [
        {"company_name": 123},
        {"technical_skills": ["Python", 123]},
        {"application_url": "not a URL"},
    ],
)
def test_job_extraction_rejects_invalid_field_types_and_values(
    field_value: dict[str, object],
) -> None:
    data = {"job_title": "Python Developer", **field_value}

    with pytest.raises(ValidationError):
        JobExtraction.model_validate(data)


@pytest.mark.parametrize("job_title", ["", "   "])
def test_job_extraction_rejects_empty_job_title(job_title: str) -> None:
    with pytest.raises(ValidationError):
        JobExtraction.model_validate({"job_title": job_title})


@pytest.mark.parametrize(
    "technical_skills",
    [
        [""],
        ["   "],
        [None],
        [123],
        "Python",
    ],
)
def test_job_extraction_rejects_invalid_technical_skills(
    technical_skills: object,
) -> None:
    with pytest.raises(ValidationError):
        JobExtraction.model_validate(
            {
                "job_title": "Python Developer",
                "technical_skills": technical_skills,
            }
        )


def test_parse_job_extraction_rejects_malformed_json() -> None:
    with pytest.raises(LLMInvalidJSONError, match="not valid JSON"):
        parse_job_extraction_response("{not valid JSON")


def test_parse_job_extraction_wraps_pydantic_validation_failure() -> None:
    data = {"job_title": "Python Developer", "technical_skills": [123]}

    with pytest.raises(LLMResponseValidationError, match="technical_skills"):
        parse_job_extraction_response(json.dumps(data))


def test_job_extraction_rejects_unexpected_extra_fields() -> None:
    data = {**VALID_JOB_DATA, "seniority": "mid-level"}

    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        JobExtraction.model_validate(data)
