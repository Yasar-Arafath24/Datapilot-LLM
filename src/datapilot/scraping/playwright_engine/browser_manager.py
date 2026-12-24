from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass

from playwright.async_api import (
    Browser,
    Page,
    Playwright,
    async_playwright,
)

from datapilot.core.exceptions import ScrapingError


@dataclass(frozen=True, slots=True)
class BrowserConfig:
    """Configuration for the shared Chromium browser process."""

    headless: bool = True
    user_agent: str | None = None

    def __post_init__(self) -> None:
        if self.user_agent is not None and not self.user_agent.strip():
            raise ValueError("User agent cannot be empty")


class PlaywrightBrowserManager:
    """Manage one Chromium process and isolated contexts for extraction pages."""

    def __init__(self, config: BrowserConfig | None = None) -> None:
        self._config = config or BrowserConfig()
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None

    async def __aenter__(self) -> PlaywrightBrowserManager:
        await self.start()
        return self

    async def __aexit__(self, *_: object) -> None:
        await self.close()

    async def start(self) -> None:
        """Start Chromium once, cleaning up Playwright if launch fails."""

        if self._browser is not None and self._browser.is_connected():
            return

        await self.close()
        playwright = await async_playwright().start()

        try:
            browser = await playwright.chromium.launch(headless=self._config.headless)
        except Exception as error:
            await playwright.stop()
            raise ScrapingError("Failed to start the Chromium browser") from error

        self._playwright = playwright
        self._browser = browser

    async def close(self) -> None:
        """Close the browser and Playwright driver, even if browser shutdown fails."""

        browser, self._browser = self._browser, None
        playwright, self._playwright = self._playwright, None

        try:
            if browser is not None:
                await browser.close()
        finally:
            if playwright is not None:
                await playwright.stop()

    @asynccontextmanager
    async def page(
        self,
        user_agent: str | None = None,
    ) -> AsyncIterator[Page]:
        """Create a fresh context and page while reusing the managed browser."""

        if self._browser is None or not self._browser.is_connected():
            raise ScrapingError("Chromium browser has not been started")

        context = await self._browser.new_context(
            user_agent=user_agent or self._config.user_agent
        )

        try:
            page = await context.new_page()
            yield page
        finally:
            await context.close()
