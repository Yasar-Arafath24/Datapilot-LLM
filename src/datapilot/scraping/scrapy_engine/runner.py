import json
import math
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import Any

from datapilot.core.exceptions import ScrapingError, ScrapingTimeoutError
from datapilot.scraping.scrapy_engine.settings import (
    build_scrapy_settings,
)
from datapilot.scraping.scrapy_engine.worker_protocol import RESULT_PREFIX


class ScrapyEngineRunner:
    """Run one isolated Scrapy crawl in a child process."""

    def __init__(
        self,
        user_agent: str = "DataPilotAI/0.1",
        download_timeout: int = 30,
        download_delay: float = 2.0,
        concurrent_requests: int = 8,
        execution_timeout: float = 300.0,
        max_response_size: int = 10 * 1024 * 1024,
    ) -> None:
        if not math.isfinite(execution_timeout) or execution_timeout <= 0:
            raise ValueError("Execution timeout must be a positive finite number")

        self._settings = build_scrapy_settings(
            user_agent=user_agent,
            download_timeout=download_timeout,
            download_delay=download_delay,
            concurrent_requests=concurrent_requests,
            max_response_size=max_response_size,
        )
        self._execution_timeout = execution_timeout
        self._has_run = False
        self._state_lock = threading.Lock()

    def _claim_runner(self) -> None:
        with self._state_lock:
            if self._has_run:
                raise RuntimeError(
                    "ScrapyEngineRunner is single-use. "
                    "Create a new runner for another crawl."
                )

            self._has_run = True

    def _run_worker(
        self,
        operation: str,
        start_url: str,
        *,
        max_depth: int | None = None,
        max_pages: int | None = None,
    ) -> list[dict[str, Any]]:
        self._claim_runner()

        payload: dict[str, Any] = {
            "operation": operation,
            "start_url": start_url,
            "settings": {
                "user_agent": self._settings.get("USER_AGENT"),
                "download_timeout": self._settings.getint("DOWNLOAD_TIMEOUT"),
                "download_delay": self._settings.getfloat("DOWNLOAD_DELAY"),
                "concurrent_requests": self._settings.getint("CONCURRENT_REQUESTS"),
                "max_response_size": self._settings.getint("DOWNLOAD_MAXSIZE"),
            },
        }

        if max_depth is not None:
            payload["max_depth"] = max_depth

        if max_pages is not None:
            payload["max_pages"] = max_pages

        command = [
            sys.executable,
            "-m",
            "datapilot.scraping.scrapy_engine.worker",
        ]
        environment = os.environ.copy()
        environment.setdefault("PYTHONIOENCODING", "utf-8")
        source_root = str(Path(__file__).resolve().parents[3])
        python_path = environment.get("PYTHONPATH", "")
        environment["PYTHONPATH"] = os.pathsep.join(
            path for path in (source_root, python_path) if path
        )

        try:
            completed = subprocess.run(
                command,
                input=json.dumps(payload),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=environment,
                timeout=self._execution_timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as error:
            raise ScrapingTimeoutError(
                f"Scrapy crawl exceeded {self._execution_timeout} seconds"
            ) from error
        except OSError as error:
            raise ScrapingError("Could not start the Scrapy worker process") from error

        if completed.returncode != 0:
            worker_error = subprocess.CalledProcessError(
                completed.returncode,
                command,
                output=completed.stdout,
                stderr=completed.stderr,
            )
            error_output = completed.stderr.strip() or completed.stdout.strip()
            details = "\n".join(error_output.splitlines()[-12:])
            raise ScrapingError(
                f"Scrapy worker exited with status {completed.returncode}: {details}"
            ) from worker_error

        result_line = next(
            (
                line
                for line in reversed(completed.stdout.splitlines())
                if line.startswith(RESULT_PREFIX)
            ),
            None,
        )

        if result_line is None:
            raise ScrapingError(
                "Scrapy worker completed without returning crawl results"
            )

        try:
            results = json.loads(result_line.removeprefix(RESULT_PREFIX))
        except json.JSONDecodeError as error:
            raise ScrapingError("Scrapy worker returned invalid JSON") from error

        if not isinstance(results, list) or not all(
            isinstance(item, dict) for item in results
        ):
            raise ScrapingError("Scrapy worker returned an invalid result structure")

        return results

    def crawl_metadata(self, start_url: str) -> list[dict[str, Any]]:
        """Execute one metadata crawl in an isolated worker process."""

        return self._run_worker("metadata", start_url)

    def crawl_html(self, start_url: str) -> list[dict[str, Any]]:
        """Fetch raw HTML using an isolated worker process."""

        return self._run_worker("html", start_url)

    def crawl_website(
        self,
        start_url: str,
        max_depth: int = 2,
        max_pages: int = 10,
    ) -> list[dict[str, Any]]:
        """Crawl internal pages within configured depth and page limits."""

        if max_depth < 0:
            raise ValueError("Maximum depth cannot be negative")

        if max_pages < 1:
            raise ValueError("Maximum pages must be at least 1")

        return self._run_worker(
            "website",
            start_url,
            max_depth=max_depth,
            max_pages=max_pages,
        )
