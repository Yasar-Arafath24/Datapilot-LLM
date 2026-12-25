import pytest

from datapilot.discovery.url_normalizer import URLNormalizer


@pytest.fixture
def normalizer() -> URLNormalizer:
    return URLNormalizer()


def test_normalizer_resolves_relative_url_and_normalizes_host_and_port(
    normalizer: URLNormalizer,
) -> None:
    normalized = normalizer.normalize(
        "../careers/",
        base_url="HTTPS://Example.COM:443/company/team/",
    )

    assert normalized == "https://example.com/company/careers/"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("http://Example.COM:80/jobs", "http://example.com/jobs"),
        ("https://Example.COM:443/jobs", "https://example.com/jobs"),
        ("https://Example.COM:8443/jobs", "https://example.com:8443/jobs"),
        ("https://Example.COM", "https://example.com/"),
        ("https://[2001:0db8::1]:443/jobs", "https://[2001:db8::1]/jobs"),
    ],
)
def test_normalizer_handles_authority_and_default_ports(
    normalizer: URLNormalizer,
    url: str,
    expected: str,
) -> None:
    assert normalizer.normalize(url) == expected


def test_normalizer_removes_fragment_and_preserves_query_order(
    normalizer: URLNormalizer,
) -> None:
    normalized = normalizer.normalize(
        "https://example.com/jobs?team=AI&role=ML#requirements"
    )

    assert normalized == "https://example.com/jobs?team=AI&role=ML"


def test_normalizer_encodes_spaces_and_unicode_path(
    normalizer: URLNormalizer,
) -> None:
    normalized = normalizer.normalize("https://example.com/careers/人工 智能")

    assert (
        normalized
        == "https://example.com/careers/%E4%BA%BA%E5%B7%A5%20%E6%99%BA%E8%83%BD"
    )


def test_normalizer_idna_encodes_hostname(normalizer: URLNormalizer) -> None:
    assert normalizer.normalize("https://münich.example/jobs") == (
        "https://xn--mnich-kva.example/jobs"
    )


def test_normalizer_preserves_userinfo_and_non_root_trailing_slash(
    normalizer: URLNormalizer,
) -> None:
    assert normalizer.normalize("https://user:pass@EXAMPLE.com/jobs/") == (
        "https://user:pass@example.com/jobs/"
    )
    assert normalizer.normalize("https://example.com/jobs") != normalizer.normalize(
        "https://example.com/jobs/"
    )


def test_normalize_many_deduplicates_without_reordering(
    normalizer: URLNormalizer,
) -> None:
    normalized = normalizer.normalize_many(
        [
            "HTTPS://Example.com:443/jobs#role",
            "https://example.com/jobs",
            "/careers",
            "https://example.com/careers",
        ],
        base_url="https://example.com/",
    )

    assert normalized == [
        "https://example.com/jobs",
        "https://example.com/careers",
    ]


def test_normalizer_resolves_canonical_link_relative_to_source_page(
    normalizer: URLNormalizer,
) -> None:
    html = """
        <html>
            <head>
                <link rel="canonical" href="../jobs/ai-engineer?team=AI#top">
            </head>
        </html>
    """

    canonical = normalizer.extract_canonical_url(
        html,
        "https://example.com/company/careers/",
    )

    assert canonical == "https://example.com/company/jobs/ai-engineer?team=AI"


def test_normalizer_returns_none_when_canonical_is_missing(
    normalizer: URLNormalizer,
) -> None:
    assert (
        normalizer.extract_canonical_url(
            "<html><head></head></html>",
            "https://example.com/",
        )
        is None
    )


@pytest.mark.parametrize(
    "url",
    [
        "",
        "mailto:jobs@example.com",
        "ftp://example.com/jobs",
        "https:///missing-host",
        "https://example.com:99999/jobs",
    ],
)
def test_normalizer_rejects_empty_or_non_http_urls(
    normalizer: URLNormalizer,
    url: str,
) -> None:
    with pytest.raises(ValueError):
        normalizer.normalize(url)
