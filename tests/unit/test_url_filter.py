import pytest

from datapilot.discovery.link_discovery import (
    LinkCandidate,
    LinkDiscoveryMethod,
)
from datapilot.discovery.url_filter import (
    URLFilter,
    URLFilterConfig,
)


def create_candidate(
    url: str,
    anchor_text: str = "Link",
    source_url: str = "https://example.com/",
) -> LinkCandidate:
    return LinkCandidate(
        source_url=source_url,
        url=url,
        anchor_text=anchor_text,
        method=LinkDiscoveryMethod.HTML_ANCHOR,
    )


def test_filter_keeps_internal_relative_navigation_links() -> None:
    candidates = [
        create_candidate("/careers", "Careers"),
        create_candidate("jobs/ai-engineer", "AI Engineer"),
    ]

    filtered = URLFilter().filter(candidates, "https://example.com/")

    assert [link.normalized_url for link in filtered] == [
        "https://example.com/careers",
        "https://example.com/jobs/ai-engineer",
    ]
    assert [link.candidate.anchor_text for link in filtered] == [
        "Careers",
        "AI Engineer",
    ]


def test_filter_rejects_external_domains_by_default() -> None:
    filtered = URLFilter().filter(
        [
            create_candidate("https://example.com/jobs"),
            create_candidate("https://outside.test/jobs"),
        ],
        "https://example.com/",
    )

    assert [link.normalized_url for link in filtered] == ["https://example.com/jobs"]


def test_filter_supports_allowed_domains_and_subdomains() -> None:
    url_filter = URLFilter(
        URLFilterConfig(
            internal_only=False,
            allowed_domains=("careers.example.net",),
        )
    )

    filtered = url_filter.filter(
        [
            create_candidate("https://jobs.careers.example.net/openings"),
            create_candidate("https://unrelated.example.net/jobs"),
        ],
        "https://example.com/",
    )

    assert [link.normalized_url for link in filtered] == [
        "https://jobs.careers.example.net/openings"
    ]


def test_disallowed_domain_overrides_internal_and_allowed_rules() -> None:
    url_filter = URLFilter(
        URLFilterConfig(
            allowed_domains=("example.com",),
            disallowed_domains=("private.example.com",),
        )
    )

    filtered = url_filter.filter(
        [
            create_candidate("https://private.example.com/internal"),
            create_candidate("https://example.com/careers"),
        ],
        "https://example.com/",
    )

    assert [link.normalized_url for link in filtered] == ["https://example.com/careers"]


@pytest.mark.parametrize(
    "url",
    [
        "javascript:void(0)",
        "mailto:jobs@example.com",
        "tel:+15551234567",
        "ftp://example.com/jobs",
    ],
)
def test_filter_rejects_non_http_schemes(url: str) -> None:
    assert (
        URLFilter().filter(
            [create_candidate(url)],
            "https://example.com/",
        )
        == []
    )


def test_filter_excludes_asset_extensions_but_keeps_pdf_by_default() -> None:
    filtered = URLFilter().filter(
        [
            create_candidate("/assets/logo.PNG"),
            create_candidate("/documents/role.pdf"),
        ],
        "https://example.com/",
    )

    assert [link.normalized_url for link in filtered] == [
        "https://example.com/documents/role.pdf"
    ]


def test_filter_accepts_configured_file_extensions() -> None:
    url_filter = URLFilter(URLFilterConfig(excluded_extensions=(".PDF",)))

    assert (
        url_filter.filter(
            [create_candidate("/documents/role.pdf?download=1")],
            "https://example.com/",
        )
        == []
    )


def test_filter_applies_excluded_url_patterns() -> None:
    url_filter = URLFilter(
        URLFilterConfig(excluded_url_patterns=(r"/(privacy|legal)([-/]|$)",))
    )

    filtered = url_filter.filter(
        [
            create_candidate("/privacy-policy"),
            create_candidate("/legal/terms"),
            create_candidate("/careers"),
        ],
        "https://example.com/",
    )

    assert [link.normalized_url for link in filtered] == ["https://example.com/careers"]


def test_filter_deduplicates_normalized_urls_and_keeps_anchor_evidence() -> None:
    filtered = URLFilter().filter(
        [
            create_candidate("https://EXAMPLE.com:443/jobs#ai", "Open roles"),
            create_candidate("/jobs", "AI Engineer"),
            create_candidate("/jobs", "Open roles"),
        ],
        "https://example.com/",
    )

    assert len(filtered) == 1
    assert filtered[0].normalized_url == "https://example.com/jobs"
    assert filtered[0].anchor_texts == ("Open roles", "AI Engineer")


def test_filter_uses_injected_robots_policy() -> None:
    checked_urls: list[str] = []

    def robots_checker(url: str) -> bool:
        checked_urls.append(url)
        return not url.endswith("/blocked")

    filtered = URLFilter(robots_checker=robots_checker).filter(
        [
            create_candidate("/allowed"),
            create_candidate("/blocked"),
        ],
        "https://example.com/",
    )

    assert [link.normalized_url for link in filtered] == ["https://example.com/allowed"]
    assert checked_urls == [
        "https://example.com/allowed",
        "https://example.com/blocked",
    ]


def test_filter_combines_configured_and_run_specific_robots_policies() -> None:
    url_filter = URLFilter(
        robots_checker=lambda url: not url.endswith("/private"),
    )

    filtered = url_filter.filter(
        [
            create_candidate("/allowed"),
            create_candidate("/private"),
            create_candidate("/disallowed-by-run-policy"),
        ],
        "https://example.com/",
        robots_checker=lambda url: not url.endswith("/disallowed-by-run-policy"),
    )

    assert [link.normalized_url for link in filtered] == ["https://example.com/allowed"]


@pytest.mark.parametrize(
    ("config", "message"),
    [
        (URLFilterConfig(allowed_domains=("",)), "allowed domain"),
        (
            URLFilterConfig(disallowed_domains=("example.com/path",)),
            "disallowed domain",
        ),
        (URLFilterConfig(excluded_url_patterns=("[",)), "Invalid excluded URL pattern"),
        (URLFilterConfig(excluded_extensions=("pdf",)), "file extension"),
    ],
)
def test_filter_rejects_invalid_configuration(
    config: URLFilterConfig,
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        URLFilter(config)
