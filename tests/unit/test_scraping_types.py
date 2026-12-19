
from datapilot.scraping.types import ScrapeRecord


def test_scrape_record_structure():
    record: ScrapeRecord = {
        "source_url": "https://example.com",
        "source_name": "Example Website",
        "content": "Sample extracted content",
        "status": "success",
    }

    assert record["source_url"] == "https://example.com"
    assert record["source_name"] == "Example Website"
    assert record["content"] == "Sample extracted content"
    assert record["status"] == "success"


def test_scrape_record_failed_status():
    record: ScrapeRecord = {
        "source_url": "https://example.com",
        "source_name": "Example Website",
        "content": "",
        "status": "failed",
    }

    assert record["status"] == "failed"
