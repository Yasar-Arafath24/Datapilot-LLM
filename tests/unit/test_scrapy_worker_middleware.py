from unittest.mock import Mock

from datapilot.scraping.scrapy_engine.worker_middleware import (
    WorkerFailureRecorder,
)


def test_worker_failure_recorder_clears_and_records_failures() -> None:
    WorkerFailureRecorder.failures.append("previous crawl failure")

    recorder = WorkerFailureRecorder.from_crawler(Mock())
    error = ConnectionError("connection refused")

    recorder.process_exception(
        Mock(),
        error,
        Mock(),
    )

    assert WorkerFailureRecorder.failures == ["ConnectionError: connection refused"]
