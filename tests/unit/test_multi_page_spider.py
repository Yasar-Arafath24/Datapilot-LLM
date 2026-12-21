import pytest
from scrapy.http import HtmlResponse, Request

from datapilot.scraping.spiders.multi_page_spider import (
    MultiPageHTMLSpider,
)


def test_multi_page_spider_initializes() -> None:
    spider = MultiPageHTMLSpider(
        start_url="https://example.com",
        max_depth=2,
        max_pages=10,
    )

    assert spider.start_urls == ["https://example.com"]
    assert spider.allowed_domains == ["example.com"]


@pytest.mark.parametrize(
    "url",
    [
        "invalid-url",
        "ftp://example.com",
        "https://",
    ],
)
def test_multi_page_spider_rejects_invalid_url(url: str) -> None:
    with pytest.raises(ValueError):
        MultiPageHTMLSpider(start_url=url)


def test_multi_page_spider_rejects_negative_depth() -> None:
    with pytest.raises(ValueError):
        MultiPageHTMLSpider(
            start_url="https://example.com",
            max_depth=-1,
        )


def test_multi_page_spider_rejects_invalid_page_limit() -> None:
    with pytest.raises(ValueError):
        MultiPageHTMLSpider(
            start_url="https://example.com",
            max_pages=0,
        )


def test_multi_page_spider_extracts_page_html() -> None:
    spider = MultiPageHTMLSpider(
        start_url="https://example.com",
    )

    html = "<html><body><h1>DataPilot</h1></body></html>"

    response = HtmlResponse(
        url="https://example.com",
        body=html.encode("utf-8"),
        encoding="utf-8",
        request=Request(url="https://example.com"),
    )

    results = list(spider.parse_page(response))

    assert len(results) == 1
    assert results[0]["source_url"] == "https://example.com"
    assert results[0]["html"] == html
    assert results[0]["depth"] == 0


def test_multi_page_spider_does_not_emit_more_than_page_limit() -> None:
    spider = MultiPageHTMLSpider(
        start_url="https://example.com",
        max_pages=1,
    )
    response = HtmlResponse(
        url="https://example.com",
        body=b"<html><body>First page</body></html>",
        encoding="utf-8",
        request=Request(url="https://example.com"),
    )
    second_response = HtmlResponse(
        url="https://example.com/second",
        body=b"<html><body>Second page</body></html>",
        encoding="utf-8",
        request=Request(url="https://example.com/second"),
    )

    assert len(list(spider.parse_page(response))) == 1
    assert list(spider.parse_page(second_response)) == []
