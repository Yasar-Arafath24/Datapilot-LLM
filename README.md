
# DataPilot AI

### Autonomous Web-to-Database Intelligence

DataPilot AI is an AI-powered data intelligence platform that
autonomously discovers permitted web sources, extracts information,
converts unstructured content into structured records, validates
data quality, and stores the results in a relational database.

## Core Capabilities

- Autonomous URL discovery
- Static and dynamic web scraping
- LLM-based structured extraction
- Adaptive schema discovery
- Data validation and normalization
- Entity resolution and deduplication
- PostgreSQL integration
- Automated analytics and reporting
- Incremental extraction and monitoring

## Technology Stack

- Python 3.13
- FastAPI
- Scrapy
- Playwright
- BeautifulSoup
- LangGraph
- Pydantic
- PostgreSQL
- Redis
- SQLAlchemy
- Alembic
- Pytest

## Architecture

The application follows a modular monolithic architecture
with independently organized application components.

## Website Extraction

Static extraction remains the default. From an async context, opt into
browser-rendered extraction for pages that populate content with JavaScript:

```python
from datapilot.scraping.extraction_strategy import (
    ExtractionMode,
    HTMLExtractionStrategy,
)
from datapilot.scraping.models import ScrapeTarget

result = await HTMLExtractionStrategy().extract(
    ScrapeTarget("https://example.com", "Example"),
    mode=ExtractionMode.DYNAMIC,
    wait_for_selector="main",
)
```

Dynamic extraction requires the Playwright Chromium browser. Install it once
in the active Python environment with
`python -m playwright install chromium`. Bounded next-page, page-number,
load-more, and infinite-scroll options are available through
`PlaywrightHTMLExtractionService.extract_pages`.

## Development Status

Currently under active development.

## License

To be determined.
