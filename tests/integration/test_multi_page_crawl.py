import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from textwrap import dedent
from urllib.parse import urlsplit

import pytest


class MultiPageWebsiteHandler(BaseHTTPRequestHandler):
    """Serve a controlled multi-page website for integration tests."""

    pages = {
        "/": """
            <html>
                <head><title>Home</title></head>
                <body>
                    <h1>Home Page</h1>
                    <a href="/about">About</a>
                    <a href="/careers">Careers</a>
                    <a href="/about">About Again</a>
                </body>
            </html>
        """,
        "/about": """
            <html>
                <head><title>About</title></head>
                <body>
                    <h1>About Page</h1>
                    <a href="/team">Our Team</a>
                </body>
            </html>
        """,
        "/careers": """
            <html>
                <head><title>Careers</title></head>
                <body><h1>Careers Page</h1></body>
            </html>
        """,
        "/team": """
            <html>
                <head><title>Team</title></head>
                <body>
                    <h1>Team Page</h1>
                    <a href="/deep">Deep Page</a>
                </body>
            </html>
        """,
        "/deep": """
            <html>
                <head><title>Deep</title></head>
                <body><h1>Depth Three Page</h1></body>
            </html>
        """,
    }

    def do_GET(self) -> None:
        """Return robots.txt or a controlled HTML page."""

        if self.path == "/robots.txt":
            content = b"User-agent: *\nAllow: /\n"
            status = 200
            content_type = "text/plain"

        else:
            page = self.pages.get(self.path)

            if page is None:
                content = b"Page not found"
                status = 404
                content_type = "text/plain"
            else:
                content = dedent(page).encode("utf-8")
                status = 200
                content_type = "text/html; charset=utf-8"

        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def log_message(self, format: str, *args: object) -> None:
        """Suppress HTTP server console logs."""


@pytest.fixture
def local_website() -> Iterator[str]:
    """Start a local HTTP server for multi-page crawling tests."""

    server = ThreadingHTTPServer(
        ("127.0.0.1", 0),
        MultiPageWebsiteHandler,
    )

    thread = threading.Thread(
        target=server.serve_forever,
        daemon=True,
    )
    thread.start()

    host, port = server.server_address
    base_url = f"http://{host}:{port}/"

    try:
        yield base_url
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def run_multi_page_crawl(
    start_url: str,
    max_depth: int,
    max_pages: int,
) -> list[dict[str, object]]:
    """Execute a crawl in a subprocess to isolate the Twisted reactor."""

    project_root = Path(__file__).resolve().parents[2]

    script = (
        dedent(
            """
        import json

        from datapilot.scraping.scrapy_engine.runner import (
            ScrapyEngineRunner,
        )

        runner = ScrapyEngineRunner(
            download_delay=0,
            concurrent_requests=1,
        )

        results = runner.crawl_website(
            start_url=START_URL,
            max_depth=MAX_DEPTH,
            max_pages=MAX_PAGES,
        )

        print(json.dumps(results))
        """
        )
        .replace(
            "START_URL",
            repr(start_url),
        )
        .replace(
            "MAX_DEPTH",
            str(max_depth),
        )
        .replace(
            "MAX_PAGES",
            str(max_pages),
        )
    )

    environment = os.environ.copy()
    source_path = str(project_root / "src")
    existing_pythonpath = environment.get("PYTHONPATH", "")

    environment["PYTHONPATH"] = os.pathsep.join(
        path for path in (source_path, existing_pythonpath) if path
    )

    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert completed.returncode == 0, (
        f"Multi-page crawl failed.\n"
        f"STDOUT:\n{completed.stdout}\n"
        f"STDERR:\n{completed.stderr}"
    )

    output_lines = completed.stdout.strip().splitlines()
    assert output_lines, "Crawler returned no output."

    return json.loads(output_lines[-1])


def test_multi_page_crawl_respects_depth_limit(
    local_website: str,
) -> None:
    """Verify that crawling stops at the configured depth."""

    results = run_multi_page_crawl(
        start_url=local_website,
        max_depth=2,
        max_pages=10,
    )

    crawled_paths = {urlsplit(str(item["source_url"])).path for item in results}

    assert crawled_paths == {
        "/",
        "/about",
        "/careers",
        "/team",
    }

    assert "/deep" not in crawled_paths

    depths = {urlsplit(str(item["source_url"])).path: item["depth"] for item in results}

    assert depths["/"] == 0
    assert depths["/about"] == 1
    assert depths["/careers"] == 1
    assert depths["/team"] == 2

    for item in results:
        assert isinstance(item["html"], str)
        assert item["html"].strip()


def test_multi_page_crawl_respects_page_limit(
    local_website: str,
) -> None:
    """Verify that crawling does not exceed the configured page count."""

    results = run_multi_page_crawl(
        start_url=local_website,
        max_depth=3,
        max_pages=2,
    )

    assert len(results) == 2

    crawled_paths = {urlsplit(str(item["source_url"])).path for item in results}

    assert "/" in crawled_paths


def run_multi_page_extraction(
    start_url: str,
    max_depth: int,
    max_pages: int,
) -> list[dict[str, object]]:
    """Run the complete multi-page extraction service in a subprocess."""

    project_root = Path(__file__).resolve().parents[2]

    script = (
        dedent(
            """
        import json
        from dataclasses import asdict

        from datapilot.scraping.models import ScrapeTarget
        from datapilot.scraping.multi_page_service import (
            MultiPageHTMLExtractionService,
        )

        service = MultiPageHTMLExtractionService()

        results = service.extract(
            target=ScrapeTarget(
                url=START_URL,
                source_name="Integration Test Website",
            ),
            max_depth=MAX_DEPTH,
            max_pages=MAX_PAGES,
        )

        print(json.dumps([asdict(result) for result in results]))
        """
        )
        .replace(
            "START_URL",
            repr(start_url),
        )
        .replace(
            "MAX_DEPTH",
            str(max_depth),
        )
        .replace(
            "MAX_PAGES",
            str(max_pages),
        )
    )

    environment = os.environ.copy()
    source_path = str(project_root / "src")
    existing_pythonpath = environment.get("PYTHONPATH", "")

    environment["PYTHONPATH"] = os.pathsep.join(
        path for path in (source_path, existing_pythonpath) if path
    )

    completed = subprocess.run(
        [sys.executable, "-c", script],
        cwd=project_root,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )

    assert completed.returncode == 0, (
        f"Multi-page extraction failed.\n"
        f"STDOUT:\n{completed.stdout}\n"
        f"STDERR:\n{completed.stderr}"
    )

    output_lines = completed.stdout.strip().splitlines()
    assert output_lines, "Extraction service returned no output."

    return json.loads(output_lines[-1])


def test_multi_page_extraction_pipeline(
    local_website: str,
) -> None:
    """Verify crawling and structured extraction work together."""

    results = run_multi_page_extraction(
        start_url=local_website,
        max_depth=2,
        max_pages=10,
    )

    assert len(results) == 4

    pages = {urlsplit(str(page["source_url"])).path: page for page in results}

    assert set(pages) == {
        "/",
        "/about",
        "/careers",
        "/team",
    }

    home = pages["/"]
    home_content = home["content"]

    assert home["depth"] == 0
    assert home_content["title"] == "Home"
    assert "Home Page" in home_content["headings"]

    about = pages["/about"]
    about_content = about["content"]

    assert about["depth"] == 1
    assert about_content["title"] == "About"
    assert "About Page" in about_content["headings"]

    careers = pages["/careers"]
    careers_content = careers["content"]

    assert careers["depth"] == 1
    assert careers_content["title"] == "Careers"
    assert "Careers Page" in careers_content["headings"]

    team = pages["/team"]
    team_content = team["content"]

    assert team["depth"] == 2
    assert team_content["title"] == "Team"
    assert "Team Page" in team_content["headings"]

    for page in results:
        content = page["content"]

        assert isinstance(content["text"], str)
        assert content["text"].strip()
        assert isinstance(content["paragraphs"], list)
        assert isinstance(content["links"], list)
        assert isinstance(content["images"], list)
        assert isinstance(content["tables"], list)
        assert isinstance(content["lists"], list)
