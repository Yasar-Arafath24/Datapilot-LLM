import pytest

from datapilot.scraping.html_parser import (
    BeautifulSoupHTMLParser,
    HTMLExtractionResult,
)


@pytest.fixture
def parser() -> BeautifulSoupHTMLParser:
    return BeautifulSoupHTMLParser()


def test_parser_returns_structured_result(
    parser: BeautifulSoupHTMLParser,
) -> None:
    result = parser.parse("<html><title>Example</title></html>")

    assert isinstance(result, HTMLExtractionResult)
    assert result.title == "Example"


def test_parser_extracts_metadata(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <head>
            <title>DataPilot</title>
            <meta name="description" content="AI platform">
        </head>
    </html>
    """

    result = parser.parse(html)

    assert result.title == "DataPilot"
    assert result.description == "AI platform"


def test_parser_extracts_headings_and_paragraphs(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <h1>Main heading</h1>
            <h2>Sub heading</h2>
            <p>First paragraph.</p>
            <p>Second paragraph.</p>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert result.headings == [
        "Main heading",
        "Sub heading",
    ]

    assert result.paragraphs == [
        "First paragraph.",
        "Second paragraph.",
    ]


def test_parser_removes_unwanted_elements(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <script>alert('test')</script>
            <style>.hidden { display: none; }</style>
            <nav>Navigation content</nav>
            <p>Useful content</p>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert "alert" not in result.text
    assert "Navigation content" not in result.text
    assert "Useful content" in result.text


def test_parser_extracts_links_and_resolves_urls(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <a href="/about">About us</a>
        </body>
    </html>
    """

    result = parser.parse(
        html,
        base_url="https://example.com",
    )

    assert result.links == [
        {
            "text": "About us",
            "url": "https://example.com/about",
        }
    ]


def test_parser_extracts_images(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <img src="/logo.png" alt="Company logo">
        </body>
    </html>
    """

    result = parser.parse(
        html,
        base_url="https://example.com",
    )

    assert result.images == [
        {
            "src": "https://example.com/logo.png",
            "alt": "Company logo",
        }
    ]


def test_parser_extracts_tables(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <table>
        <tr><th>Name</th><th>Role</th></tr>
        <tr><td>John</td><td>Engineer</td></tr>
    </table>
    """

    result = parser.parse(html)

    assert result.tables == [
        {
            "headers": ["Name", "Role"],
            "rows": [["John", "Engineer"]],
        }
    ]


def test_parser_extracts_lists(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <ul>
        <li>Python</li>
        <li>Scrapy</li>
    </ul>
    """

    result = parser.parse(html)

    assert result.lists == [
        {
            "type": "ul",
            "items": ["Python", "Scrapy"],
        }
    ]


def test_parser_rejects_empty_html(
    parser: BeautifulSoupHTMLParser,
) -> None:
    with pytest.raises(ValueError, match="HTML content cannot be empty"):
        parser.parse("")


def test_parser_extracts_lazy_loaded_images(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <img data-src="/images/python.png" alt="Python logo">
            <img data-lazy-src="/images/scrapy.png" alt="Scrapy logo">
            <img data-original="/images/database.png" alt="Database">
        </body>
    </html>
    """

    result = parser.parse(
        html,
        base_url="https://example.com",
    )

    assert result.images == [
        {
            "src": "https://example.com/images/python.png",
            "alt": "Python logo",
        },
        {
            "src": "https://example.com/images/scrapy.png",
            "alt": "Scrapy logo",
        },
        {
            "src": "https://example.com/images/database.png",
            "alt": "Database",
        },
    ]


def test_parser_preserves_nested_list_hierarchy(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <ul>
                <li>
                    Programming
                    <ul>
                        <li>Python</li>
                        <li>Java</li>
                    </ul>
                </li>
                <li>Database</li>
            </ul>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert result.lists == [
        {
            "type": "ul",
            "items": [
                {
                    "text": "Programming",
                    "children": [
                        {
                            "type": "ul",
                            "items": ["Python", "Java"],
                        }
                    ],
                },
                "Database",
            ],
        }
    ]


def test_parser_removes_duplicate_paragraphs(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <p>Python is powerful.</p>
            <p>Python is powerful.</p>
            <p>PYTHON IS POWERFUL.</p>
            <p>Scrapy is useful.</p>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert result.paragraphs == [
        "Python is powerful.",
        "Scrapy is useful.",
    ]


def test_parser_removes_duplicate_links(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <a href="/about">About us</a>
            <a href="/about">About us</a>
            <a href="/about">Company information</a>
            <a href="/contact">Contact us</a>
        </body>
    </html>
    """

    result = parser.parse(
        html,
        base_url="https://example.com",
    )

    assert result.links == [
        {
            "text": "About us",
            "url": "https://example.com/about",
        },
        {
            "text": "Company information",
            "url": "https://example.com/about",
        },
        {
            "text": "Contact us",
            "url": "https://example.com/contact",
        },
    ]


def test_parser_normalizes_paragraph_whitespace(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <p>
                Python
                is       powerful.
            </p>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert result.paragraphs == ["Python is powerful."]


def test_parser_extracts_article_as_main_content(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <nav>Home About Contact</nav>
            <article>
                <h1>Python Development</h1>
                <p>Python is used for backend development.</p>
                <p>It is also useful for automation.</p>
            </article>
            <footer>Copyright 2026</footer>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert result.main_content == (
        "Python Development "
        "Python is used for backend development. "
        "It is also useful for automation."
    )

    assert "Home About Contact" not in result.main_content
    assert "Copyright 2026" not in result.main_content


def test_parser_extracts_main_element(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <div class="sidebar">Sidebar information</div>
            <main>
                <h1>Data Engineering</h1>
                <p>Data engineering manages data pipelines.</p>
            </main>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert "Data Engineering" in result.main_content
    assert "data pipelines" in result.main_content
    assert "Sidebar information" not in result.main_content


def test_parser_uses_body_as_fallback(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <div>
                <h1>Welcome</h1>
                <p>This is a simple website.</p>
            </div>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert result.main_content == "Welcome This is a simple website."


def test_parser_extracts_common_content_class(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <div class="sidebar">Unrelated sidebar</div>
            <div class="article-content">
                <h1>Machine Learning</h1>
                <p>Machine learning identifies patterns.</p>
            </div>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert "Machine Learning" in result.main_content
    assert "identifies patterns" in result.main_content
    assert "Unrelated sidebar" not in result.main_content


def test_parser_removes_hidden_elements(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <p>Visible content that should remain.</p>
            <p hidden>Hidden content.</p>
            <p aria-hidden="true">Invisible content.</p>
            <p style="display: none;">CSS hidden content.</p>
            <p style="visibility: hidden;">Another hidden element.</p>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert result.paragraphs == ["Visible content that should remain."]

    assert "Hidden content" not in result.text
    assert "Invisible content" not in result.text


def test_parser_removes_promotional_elements(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <article>
                <p>This is useful article content.</p>
            </article>

            <div class="advertisement">
                Buy our product.
            </div>

            <div class="cookie-banner">
                Accept cookies.
            </div>

            <div class="newsletter-popup">
                Subscribe now.
            </div>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert "This is useful article content." in result.text
    assert "Buy our product." not in result.text
    assert "Accept cookies." not in result.text
    assert "Subscribe now." not in result.text


def test_parser_selects_largest_meaningful_content_candidate(
    parser: BeautifulSoupHTMLParser,
) -> None:
    html = """
    <html>
        <body>
            <article>
                <p>Short article content.</p>
            </article>

            <main>
                <p>
                    This is the longer main content section containing
                    meaningful information about Python, web scraping,
                    automation and structured data extraction.
                </p>
            </main>
        </body>
    </html>
    """

    result = parser.parse(html)

    assert "longer main content section" in result.main_content
    assert "Short article content" not in result.main_content
