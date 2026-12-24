from unittest.mock import AsyncMock, Mock

import pytest

from datapilot.scraping.extraction_strategy import (
    ExtractionMode,
    HTMLExtractionStrategy,
)
from datapilot.scraping.html_parser import HTMLExtractionResult
from datapilot.scraping.models import ScrapeTarget


def create_result() -> HTMLExtractionResult:
    return HTMLExtractionResult(
        title="Example",
        description="",
        headings=[],
        paragraphs=[],
        links=[],
        images=[],
        tables=[],
        lists=[],
        main_content="",
        text="",
    )


@pytest.mark.asyncio
async def test_strategy_defaults_to_static_without_starting_dynamic_service() -> None:
    result = create_result()
    static_service = Mock()
    static_service.extract.return_value = result
    dynamic_service = Mock()
    dynamic_service.extract = AsyncMock()
    strategy = HTMLExtractionStrategy(static_service, dynamic_service)
    target = ScrapeTarget("https://example.com", "Example")

    assert await strategy.extract(target) is result

    static_service.extract.assert_called_once_with(target)
    dynamic_service.extract.assert_not_awaited()


@pytest.mark.asyncio
async def test_strategy_selects_dynamic_service_and_wait_selector() -> None:
    result = create_result()
    static_service = Mock()
    dynamic_service = Mock()
    dynamic_service.extract = AsyncMock(return_value=result)
    strategy = HTMLExtractionStrategy(static_service, dynamic_service)
    target = ScrapeTarget("https://example.com", "Example")

    assert (
        await strategy.extract(
            target,
            mode=ExtractionMode.DYNAMIC,
            wait_for_selector="main",
        )
        is result
    )

    dynamic_service.extract.assert_awaited_once_with(
        target,
        wait_for_selector="main",
    )
    static_service.extract.assert_not_called()
