import pytest
from pydantic import ValidationError

from datapilot.discovery.models import (
    DiscoveryMethod,
    DiscoveryResult,
    DiscoveryStatus,
)


def test_discovery_result_serializes_provenance_and_scoring() -> None:
    result = DiscoveryResult(
        original_url="https://EXAMPLE.test/jobs#engineering",
        normalized_url="https://example.test/jobs",
        source_url="https://example.test/careers",
        discovery_method=DiscoveryMethod.HTML_ANCHOR,
        anchor_text="AI Engineer",
        page_title="AI Engineer roles",
        meta_description="Open engineering positions",
        relevance_score=87.5,
        relevance_explanation=["path: matched job and engineer"],
        discovery_depth=1,
        metadata={"ranking_version": "deterministic-v1"},
    )

    assert result.model_dump(mode="json") == {
        "original_url": "https://EXAMPLE.test/jobs#engineering",
        "normalized_url": "https://example.test/jobs",
        "source_url": "https://example.test/careers",
        "discovery_method": "html_anchor",
        "anchor_text": "AI Engineer",
        "page_title": "AI Engineer roles",
        "meta_description": "Open engineering positions",
        "relevance_score": 87.5,
        "relevance_explanation": ["path: matched job and engineer"],
        "discovery_depth": 1,
        "discovery_status": "discovered",
        "metadata": {"ranking_version": "deterministic-v1"},
    }


def test_discovery_result_defaults_are_independent() -> None:
    first = DiscoveryResult(
        original_url="https://example.test/jobs",
        normalized_url="https://example.test/jobs",
        discovery_method=DiscoveryMethod.SITEMAP,
    )
    second = DiscoveryResult(
        original_url="https://example.test/careers",
        normalized_url="https://example.test/careers",
        discovery_method=DiscoveryMethod.ROBOTS_SITEMAP,
    )
    first.metadata["source"] = "robots.txt"
    first.relevance_explanation.append("path: no matches")

    assert second.metadata == {}
    assert second.relevance_explanation == []
    assert second.discovery_status is DiscoveryStatus.DISCOVERED


@pytest.mark.parametrize(
    "field,value",
    [
        ("original_url", "javascript:void(0)"),
        ("normalized_url", "https:///missing-host"),
        ("source_url", "mailto:jobs@example.test"),
    ],
)
def test_discovery_result_rejects_non_http_urls(
    field: str,
    value: str,
) -> None:
    data = {
        "original_url": "https://example.test/jobs",
        "normalized_url": "https://example.test/jobs",
        "discovery_method": DiscoveryMethod.HTML_ANCHOR,
        field: value,
    }

    with pytest.raises(ValidationError):
        DiscoveryResult.model_validate(data)


@pytest.mark.parametrize(
    "field,value",
    [
        ("relevance_score", -0.1),
        ("relevance_score", 100.1),
        ("discovery_depth", -1),
    ],
)
def test_discovery_result_rejects_out_of_range_values(
    field: str,
    value: float | int,
) -> None:
    data = {
        "original_url": "https://example.test/jobs",
        "normalized_url": "https://example.test/jobs",
        "discovery_method": DiscoveryMethod.HTML_ANCHOR,
        field: value,
    }

    with pytest.raises(ValidationError):
        DiscoveryResult.model_validate(data)
