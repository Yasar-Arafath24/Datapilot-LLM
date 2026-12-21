import json
import subprocess
import threading
from unittest.mock import Mock

import pytest

from datapilot.core.exceptions import ScrapingError, ScrapingTimeoutError
from datapilot.scraping.scrapy_engine.runner import ScrapyEngineRunner
from datapilot.scraping.scrapy_engine.worker_protocol import RESULT_PREFIX


def completed_worker(
    results: list[dict[str, object]],
) -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(
        args=[],
        returncode=0,
        stdout=RESULT_PREFIX + json.dumps(results),
        stderr="",
    )


def test_engine_runner_initializes() -> None:
    runner = ScrapyEngineRunner()

    assert runner._settings.get("BOT_NAME") == "datapilot"
    assert runner._settings.getbool("ROBOTSTXT_OBEY") is True
    assert runner._settings.getint("DOWNLOAD_MAXSIZE") == 10 * 1024 * 1024
    assert runner._execution_timeout == 300


def test_engine_runner_accepts_custom_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = Mock(return_value=completed_worker([{"html": "<p>Example</p>"}]))
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )

    runner = ScrapyEngineRunner(
        user_agent="DataPilotAI/Test",
        download_timeout=45,
        download_delay=1.5,
        concurrent_requests=4,
        execution_timeout=20,
        max_response_size=2048,
    )

    assert runner._settings.get("USER_AGENT") == "DataPilotAI/Test"
    assert runner._settings.getint("DOWNLOAD_TIMEOUT") == 45
    assert runner._settings.getfloat("DOWNLOAD_DELAY") == 1.5
    assert runner._settings.getint("CONCURRENT_REQUESTS") == 4
    assert runner._settings.getint("DOWNLOAD_MAXSIZE") == 2048
    assert runner._execution_timeout == 20

    assert runner.crawl_html("https://example.com") == [{"html": "<p>Example</p>"}]

    payload = json.loads(worker.call_args.kwargs["input"])
    assert payload["settings"]["max_response_size"] == 2048
    assert worker.call_args.kwargs["timeout"] == 20


def test_engine_runner_rejects_repeated_execution(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = Mock(return_value=completed_worker([]))
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )
    runner = ScrapyEngineRunner()

    runner.crawl_metadata("https://example.com")

    with pytest.raises(RuntimeError, match="single-use"):
        runner.crawl_html("https://example.com")

    worker.assert_called_once()


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan")])
def test_engine_runner_rejects_invalid_execution_timeout(
    timeout: float,
) -> None:
    with pytest.raises(ValueError, match="positive finite"):
        ScrapyEngineRunner(execution_timeout=timeout)


def test_engine_runner_enforces_single_use_concurrently(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker_started = threading.Event()
    release_worker = threading.Event()
    worker = Mock()

    def run_worker(*args: object, **kwargs: object) -> subprocess.CompletedProcess[str]:
        worker_started.set()
        assert release_worker.wait(timeout=5)
        return completed_worker([])

    worker.side_effect = run_worker
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )
    runner = ScrapyEngineRunner()
    first_call = threading.Thread(
        target=runner.crawl_metadata,
        args=("https://example.com",),
    )
    first_call.start()

    assert worker_started.wait(timeout=5)
    try:
        with pytest.raises(RuntimeError, match="single-use"):
            runner.crawl_html("https://example.com")
    finally:
        release_worker.set()
        first_call.join(timeout=5)

    assert not first_call.is_alive()
    worker.assert_called_once()


def test_engine_runner_passes_website_limits_to_worker(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = Mock(return_value=completed_worker([{"depth": 0}]))
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )
    runner = ScrapyEngineRunner()

    assert runner.crawl_website(
        "https://example.com",
        max_depth=3,
        max_pages=5,
    ) == [{"depth": 0}]

    payload = json.loads(worker.call_args.kwargs["input"])
    assert payload["operation"] == "website"
    assert payload["max_depth"] == 3
    assert payload["max_pages"] == 5


@pytest.mark.parametrize(
    ("max_depth", "max_pages", "message"),
    [
        (-1, 10, "Maximum depth cannot be negative"),
        (2, 0, "Maximum pages must be at least 1"),
    ],
)
def test_engine_runner_rejects_invalid_website_limits(
    max_depth: int,
    max_pages: int,
    message: str,
) -> None:
    runner = ScrapyEngineRunner()

    with pytest.raises(ValueError, match=message):
        runner.crawl_website(
            "https://example.com",
            max_depth=max_depth,
            max_pages=max_pages,
        )


def test_engine_runner_wraps_worker_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = Mock(side_effect=subprocess.TimeoutExpired("worker", timeout=1))
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )
    runner = ScrapyEngineRunner(execution_timeout=1)

    with pytest.raises(ScrapingTimeoutError) as error:
        runner.crawl_html("https://example.com")

    assert isinstance(error.value.__cause__, subprocess.TimeoutExpired)


def test_engine_runner_wraps_worker_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = Mock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=2,
            stdout="",
            stderr="worker crashed",
        )
    )
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )

    with pytest.raises(ScrapingError, match="worker crashed") as error:
        ScrapyEngineRunner().crawl_html("https://example.com")

    assert isinstance(error.value.__cause__, subprocess.CalledProcessError)


def test_engine_runner_rejects_missing_worker_output(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = Mock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="",
            stderr="",
        )
    )
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )

    with pytest.raises(ScrapingError, match="without returning"):
        ScrapyEngineRunner().crawl_html("https://example.com")


def test_engine_runner_preserves_worker_start_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    start_error = OSError("worker executable unavailable")
    worker = Mock(side_effect=start_error)
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )

    with pytest.raises(ScrapingError, match="Could not start") as raised:
        ScrapyEngineRunner().crawl_html("https://example.com")

    assert raised.value.__cause__ is start_error


def test_engine_runner_rejects_invalid_worker_json(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    worker = Mock(
        return_value=subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=RESULT_PREFIX + "{invalid",
            stderr="",
        )
    )
    monkeypatch.setattr(
        "datapilot.scraping.scrapy_engine.runner.subprocess.run", worker
    )

    with pytest.raises(ScrapingError, match="invalid JSON"):
        ScrapyEngineRunner().crawl_html("https://example.com")
