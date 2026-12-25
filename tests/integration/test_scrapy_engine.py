import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from socket import socket
from textwrap import dedent

import pytest

from datapilot.core.exceptions import ScrapingError, ScrapingTimeoutError
from datapilot.discovery.link_discovery import ScrapyHTMLLinkProvider
from datapilot.scraping.models import ScrapeTarget
from datapilot.scraping.scrapy_engine.runner import ScrapyEngineRunner


class LocalWebsiteHandler(BaseHTTPRequestHandler):
    """Serve controlled HTML content for Scrapy integration tests."""

    def do_GET(self) -> None:
        if self.path == "/robots.txt":
            content = b"User-agent: *\nAllow: /\n"
            status = 200
        elif self.path == "/missing":
            content = b"Page not found"
            status = 404

        else:
            content = dedent(
                """
                <!DOCTYPE html>
                <html>
                    <head>
                        <title>DataPilot Local Test</title>
                        <meta
                            name="description"
                            content="Local integration test website"
                        >
                    </head>
                    <body>
                        <nav>
                            <a href="/navigation">Navigation</a>
                        </nav>

                        <main>
                            <h1>Integration Heading</h1>
                            <h1>Second Heading</h1>

                            <p>
                                DataPilot AI extracts structured information
                                from websites using automated web scraping.
                            </p>

                            <a href="/careers">Career Opportunities</a>

                            <img
                                src="/images/logo.png"
                                alt="DataPilot Logo"
                            >

                            <table>
                                <tr>
                                    <th>Technology</th>
                                    <th>Category</th>
                                </tr>
                                <tr>
                                    <td>Python</td>
                                    <td>Programming</td>
                                </tr>
                            </table>

                            <ul>
                                <li>Web Scraping</li>
                                <li>Data Extraction</li>
                            </ul>
                        </main>
                    </body>
                </html>
                """
            ).encode("utf-8")
            status = 200

        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        """Suppress HTTP server console logs."""


@pytest.fixture
def local_website() -> Iterator[str]:
    """Start a local HTTP server for integration testing."""

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        LocalWebsiteHandler,
    )

    thread = threading.Thread(
        target=server.serve_forever,
        daemon=True,
    )

    thread.start()

    try:
        yield f"http://127.0.0.1:{server.server_port}/"

    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_scrapy_engine_crawls_local_website(
    local_website: str,
) -> None:
    """Verify the complete Scrapy crawling and extraction lifecycle."""

    project_root = Path(__file__).resolve().parents[2]

    environment = os.environ.copy()

    source_path = str(project_root / "src")
    existing_pythonpath = environment.get("PYTHONPATH", "")

    environment["PYTHONPATH"] = (
        source_path
        if not existing_pythonpath
        else source_path + os.pathsep + existing_pythonpath
    )

    script = dedent(
        """
        import json
        import sys

        from datapilot.scraping.scrapy_engine.runner import (
            ScrapyEngineRunner,
        )

        runner = ScrapyEngineRunner(
            download_timeout=10,
            download_delay=0,
            concurrent_requests=1,
        )

        items = runner.crawl_metadata(sys.argv[1])

        print("DATAPILOT_RESULT=" + json.dumps(items))
        """
    )

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            local_website,
        ],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, (
        f"Scrapy subprocess failed.\nSTDOUT:\n{result.stdout}\nSTDERR:\n{result.stderr}"
    )

    result_line = next(
        (
            line
            for line in result.stdout.splitlines()
            if line.startswith("DATAPILOT_RESULT=")
        ),
        None,
    )

    assert result_line is not None, (
        f"Scrapy did not produce its result.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    items = json.loads(result_line.removeprefix("DATAPILOT_RESULT="))

    assert len(items) == 1

    item = items[0]

    assert item["title"] == "DataPilot Local Test"
    assert item["description"] == "Local integration test website"
    assert item["headings"] == [
        "Integration Heading",
        "Second Heading",
    ]
    assert item["source_url"] == local_website


def test_html_extraction_pipeline(
    local_website: str,
) -> None:
    """Verify Scrapy fetching and BeautifulSoup extraction together."""

    project_root = Path(__file__).resolve().parents[2]

    environment = os.environ.copy()

    source_path = str(project_root / "src")
    existing_pythonpath = environment.get("PYTHONPATH", "")

    environment["PYTHONPATH"] = (
        source_path
        if not existing_pythonpath
        else source_path + os.pathsep + existing_pythonpath
    )

    script = dedent(
        """
        import json
        import sys
        from dataclasses import asdict

        from datapilot.scraping.html_service import (
            HTMLExtractionService,
        )
        from datapilot.scraping.models import ScrapeTarget
        from datapilot.scraping.scrapy_engine.runner import (
            ScrapyEngineRunner,
        )

        target = ScrapeTarget(
            url=sys.argv[1],
            source_name="Local Integration Website",
        )

        runner = ScrapyEngineRunner(
            download_timeout=10,
            download_delay=0,
            concurrent_requests=1,
        )

        service = HTMLExtractionService(runner=runner)

        result = service.extract(target)

        print(
            "DATAPILOT_RESULT="
            + json.dumps(asdict(result))
        )
        """
    )

    result = subprocess.run(
        [
            sys.executable,
            "-c",
            script,
            local_website,
        ],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert result.returncode == 0, (
        f"Extraction subprocess failed.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    result_line = next(
        (
            line
            for line in result.stdout.splitlines()
            if line.startswith("DATAPILOT_RESULT=")
        ),
        None,
    )

    assert result_line is not None, (
        f"Extraction result was not produced.\n"
        f"STDOUT:\n{result.stdout}\n"
        f"STDERR:\n{result.stderr}"
    )

    extracted = json.loads(result_line.removeprefix("DATAPILOT_RESULT="))

    assert extracted["title"] == "DataPilot Local Test"

    assert extracted["description"] == ("Local integration test website")

    assert extracted["headings"] == [
        "Integration Heading",
        "Second Heading",
    ]

    assert extracted["paragraphs"] == [
        (
            "DataPilot AI extracts structured information "
            "from websites using automated web scraping."
        )
    ]

    assert {
        "text": "Career Opportunities",
        "url": local_website + "careers",
    } in extracted["links"]

    assert {
        "src": local_website + "images/logo.png",
        "alt": "DataPilot Logo",
    } in extracted["images"]

    assert extracted["tables"] == [
        {
            "headers": ["Technology", "Category"],
            "rows": [["Python", "Programming"]],
        }
    ]

    assert extracted["lists"] == [
        {
            "type": "ul",
            "items": ["Web Scraping", "Data Extraction"],
        }
    ]

    assert "DataPilot AI extracts structured information" in (extracted["main_content"])

    assert "Career Opportunities" in extracted["text"]


def test_scrapy_runner_reports_http_errors(
    local_website: str,
) -> None:
    runner = ScrapyEngineRunner(
        download_delay=0,
        concurrent_requests=1,
        execution_timeout=20,
    )

    with pytest.raises(ScrapingError, match="Scrapy worker exited") as raised:
        runner.crawl_html(local_website + "missing")

    assert "HTTP 404" in str(raised.value)


def test_scrapy_runner_reports_connection_failures() -> None:
    with socket() as listener:
        listener.bind(("127.0.0.1", 0))
        unused_port = listener.getsockname()[1]

    runner = ScrapyEngineRunner(
        download_timeout=1,
        download_delay=0,
        concurrent_requests=1,
        execution_timeout=20,
    )

    with pytest.raises(ScrapingError, match="Scrapy worker exited") as raised:
        runner.crawl_html(f"http://127.0.0.1:{unused_port}/")

    assert "Scrapy download failed" in str(raised.value)
    assert any(
        error_name in str(raised.value)
        for error_name in ("ConnectionRefusedError", "DownloadTimeoutError")
    )


def test_scrapy_runner_timeout_terminates_worker(
    local_website: str,
) -> None:
    runner = ScrapyEngineRunner(
        download_delay=0,
        concurrent_requests=1,
        execution_timeout=0.05,
    )

    with pytest.raises(ScrapingTimeoutError, match="exceeded") as raised:
        runner.crawl_html(local_website)

    assert isinstance(raised.value.__cause__, subprocess.TimeoutExpired)


def test_scrapy_link_provider_extracts_internal_navigation_links(
    local_website: str,
) -> None:
    provider = ScrapyHTMLLinkProvider()

    links = provider.discover(ScrapeTarget(local_website, "Local Integration Website"))

    assert {(link.url, link.anchor_text) for link in links} >= {
        (local_website + "navigation", "Navigation"),
        (local_website + "careers", "Career Opportunities"),
    }
