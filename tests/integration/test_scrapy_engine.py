import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from textwrap import dedent

import pytest


class LocalWebsiteHandler(BaseHTTPRequestHandler):
    """Serve controlled HTML content for Scrapy integration tests."""

    def do_GET(self) -> None:
        if self.path == "/robots.txt":
            content = b"User-agent: *\nAllow: /\n"
            status = 200

        else:
            content = b"""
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
                    <h1>Integration Heading</h1>
                    <h1>Second Heading</h1>
                </body>
            </html>
            """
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
