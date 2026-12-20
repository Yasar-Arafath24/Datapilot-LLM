import pytest
from scrapy.http import HtmlResponse, Request

from datapilot.scraping.spiders.metadata_spider import MetadataSpider


def test_spider_initializes_with_valid_url() -> None:
    spider = MetadataSpider("https://example.com/jobs")

    assert spider.start_urls == ["https://example.com/jobs"]
    assert spider.allowed_domains == ["example.com"]


@pytest.mark.parametrize(
    "url",
    [
        "",
        "example.com",
        "ftp://example.com",
        "https:///missing-host",
    ],
)
def test_spider_rejects_invalid_urls(url: str) -> None:
    with pytest.raises(ValueError):
        MetadataSpider(url)


def test_spider_extracts_metadata_from_html() -> None:
    spider = MetadataSpider("https://example.com")

    html = """
    <html>
        <head>
            <title>AI Engineer Careers</title>
            <meta name="description"
                  content="Explore AI engineering jobs">
        </head>
        <body>
            <h1>AI Engineer</h1>
            <h1>Required Skills</h1>
        </body>
    </html>
    """

    request = Request(url="https://example.com")

    response = HtmlResponse(
        url="https://example.com",
        request=request,
        body=html.encode("utf-8"),
        encoding="utf-8",
    )

    results = list(spider.parse(response))

    assert results == [
        {
            "source_url": "https://example.com",
            "title": "AI Engineer Careers",
            "description": "Explore AI engineering jobs",
            "headings": [
                "AI Engineer",
                "Required Skills",
            ],
        }
    ]


def test_spider_handles_missing_metadata() -> None:
    spider = MetadataSpider("https://example.com")

    html = "<html><body><p>No metadata available</p></body></html>"

    response = HtmlResponse(
        url="https://example.com",
        request=Request(url="https://example.com"),
        body=html.encode("utf-8"),
        encoding="utf-8",
    )

    results = list(spider.parse(response))

    assert results[0]["title"] == ""
    assert results[0]["description"] == ""
    assert results[0]["headings"] == []
