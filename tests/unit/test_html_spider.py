from scrapy.http import HtmlResponse, Request

from datapilot.scraping.spiders.html_spider import HTMLSpider


def test_html_spider_extracts_raw_html() -> None:
    spider = HTMLSpider(start_url="https://example.com")

    html = "<html><body><h1>DataPilot AI</h1></body></html>"

    response = HtmlResponse(
        url="https://example.com",
        body=html.encode(),
        encoding="utf-8",
        request=Request(url="https://example.com"),
    )

    results = list(spider.parse(response))

    assert len(results) == 1
    assert results[0]["source_url"] == "https://example.com"
    assert "<h1>DataPilot AI</h1>" in results[0]["html"]


def test_html_spider_rejects_invalid_url() -> None:
    try:
        HTMLSpider(start_url="invalid-url")
    except ValueError as error:
        assert "valid HTTP or HTTPS URL" in str(error)
    else:
        raise AssertionError("Expected ValueError")
