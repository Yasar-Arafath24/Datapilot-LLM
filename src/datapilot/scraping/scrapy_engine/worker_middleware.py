from __future__ import annotations

from typing import ClassVar

from scrapy import Spider
from scrapy.crawler import Crawler
from scrapy.http import Request


class WorkerFailureRecorder:
    """Record terminal download failures for the worker result protocol."""

    failures: ClassVar[list[str]] = []

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> WorkerFailureRecorder:
        cls.failures.clear()
        return cls()

    def process_exception(
        self,
        request: Request,
        exception: Exception,
        spider: Spider,
    ) -> None:
        self.failures.append(f"{type(exception).__name__}: {exception}")
