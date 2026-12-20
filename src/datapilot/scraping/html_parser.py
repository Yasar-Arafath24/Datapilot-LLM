from dataclasses import dataclass
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag


@dataclass(slots=True)
class HTMLExtractionResult:
    """Structured content extracted from an HTML document."""

    title: str
    description: str
    headings: list[str]
    paragraphs: list[str]
    links: list[dict[str, str]]
    images: list[dict[str, str]]
    tables: list[dict[str, object]]
    lists: list[dict[str, object]]
    main_content: str
    text: str


class BeautifulSoupHTMLParser:
    """Parse HTML and extract clean, structured website content."""

    UNWANTED_ELEMENTS = [
        "script",
        "style",
        "noscript",
        "svg",
        "iframe",
        "canvas",
        "template",
        "nav",
        "footer",
        "aside",
        "form",
        "header",
        "dialog",
        "[hidden]",
        '[aria-hidden="true"]',
    ]

    UNWANTED_CLASSES = [
        "advertisement",
        "advert",
        "cookie-banner",
        "cookie-consent",
        "newsletter-popup",
        "social-share",
        "popup",
        "modal",
    ]

    @staticmethod
    def _normalize_text(value: str) -> str:
        """Normalize whitespace in extracted text."""
        return " ".join(value.split())

    @classmethod
    def _remove_unwanted_elements(
        cls,
        soup: BeautifulSoup,
    ) -> None:
        """Remove navigation, hidden and promotional elements."""

        selectors = cls.UNWANTED_ELEMENTS + [
            f".{class_name}" for class_name in cls.UNWANTED_CLASSES
        ]

        for element in soup.select(", ".join(selectors)):
            element.decompose()

        for element in soup.find_all(style=True):
            style = element.get("style", "")

            if not isinstance(style, str):
                continue

            normalized_style = style.lower().replace(" ", "")

            if (
                "display:none" in normalized_style
                or "visibility:hidden" in normalized_style
            ):
                element.decompose()

    def parse(
        self,
        html: str,
        base_url: str | None = None,
    ) -> HTMLExtractionResult:
        """Extract structured content from raw HTML."""

        if not html.strip():
            raise ValueError("HTML content cannot be empty")

        soup = BeautifulSoup(html, "lxml")

        title = soup.title.get_text(strip=True) if soup.title else ""

        description_tag = soup.find(
            "meta",
            attrs={"name": "description"},
        )

        description = (
            description_tag.get("content", "").strip() if description_tag else ""
        )

        self._remove_unwanted_elements(soup)

        headings = [
            heading.get_text(" ", strip=True)
            for heading in soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6"])
            if heading.get_text(strip=True)
        ]

        paragraphs = []
        seen_paragraphs = set()
        for paragraph in soup.find_all("p"):
            content = self._normalize_text(paragraph.get_text(" ", strip=True))
            if not content:
                continue
            normalized_key = content.casefold()
            if normalized_key in seen_paragraphs:
                continue
            seen_paragraphs.add(normalized_key)
            paragraphs.append(content)

        links = self._extract_links(soup, base_url)

        images = self._extract_images(soup, base_url)

        tables = self._extract_tables(soup)

        lists = self._extract_lists(soup)

        main_content = self._extract_main_content(soup)
        text = self._normalize_text(soup.get_text(" ", strip=True))

        return HTMLExtractionResult(
            title=title,
            description=description,
            headings=headings,
            paragraphs=paragraphs,
            links=links,
            images=images,
            tables=tables,
            lists=lists,
            main_content=main_content,
            text=text,
        )

    @staticmethod
    def _extract_main_content(soup: BeautifulSoup) -> str:
        """Select the most useful primary content container."""

        content_selectors = [
            "article",
            "main",
            '[role="main"]',
            "#main-content",
            ".main-content",
            "#content",
            ".post-content",
            ".article-content",
        ]

        candidates = []

        for selector in content_selectors:
            for element in soup.select(selector):
                content = " ".join(element.get_text(" ", strip=True).split())

                if len(content) >= 40:
                    candidates.append(content)

        if candidates:
            return max(candidates, key=len)

        body = soup.body

        if body:
            return " ".join(body.get_text(" ", strip=True).split())

        return " ".join(soup.get_text(" ", strip=True).split())

    @staticmethod
    def _extract_links(
        soup: BeautifulSoup,
        base_url: str | None,
    ) -> list[dict[str, str]]:
        """Extract unique hyperlinks and resolve relative URLs."""

        links = []
        seen_links = set()

        for anchor in soup.find_all("a", href=True):
            href = anchor.get("href", "").strip()

            if not href or href.lower().startswith("javascript:"):
                continue

            link_text = " ".join(anchor.get_text(" ", strip=True).split())

            url = urljoin(base_url or "", href)

            unique_key = (url, link_text.casefold())

            if unique_key in seen_links:
                continue

            seen_links.add(unique_key)

            links.append(
                {
                    "text": link_text,
                    "url": url,
                }
            )

        return links

    @staticmethod
    def _extract_images(
        soup: BeautifulSoup,
        base_url: str | None,
    ) -> list[dict[str, str]]:
        """Extract regular and lazy-loaded image URLs."""

        images = []

        image_attributes = (
            "src",
            "data-src",
            "data-lazy-src",
            "data-original",
        )

        for image in soup.find_all("img"):
            image_url = ""

            for attribute in image_attributes:
                candidate = image.get(attribute)

                if isinstance(candidate, str) and candidate.strip():
                    image_url = candidate.strip()
                    break

            if not image_url:
                srcset = image.get("srcset")

                if isinstance(srcset, str) and srcset.strip():
                    first_candidate = srcset.split(",")[0].strip()
                    image_url = first_candidate.split()[0]

            if not image_url:
                continue

            alt = image.get("alt", "")
            alt_text = alt.strip() if isinstance(alt, str) else ""

            images.append(
                {
                    "src": urljoin(base_url or "", image_url),
                    "alt": alt_text,
                }
            )

        return images

    @staticmethod
    def _extract_tables(
        soup: BeautifulSoup,
    ) -> list[dict[str, object]]:
        """Extract table headers and rows."""

        tables = []

        for table in soup.find_all("table"):
            rows = table.find_all("tr")

            headers = []
            data_rows = []

            for index, row in enumerate(rows):
                cells = row.find_all(
                    ["th", "td"],
                    recursive=False,
                )

                values = [cell.get_text(" ", strip=True) for cell in cells]

                if index == 0 and row.find("th"):
                    headers = values
                elif values:
                    data_rows.append(values)

            tables.append(
                {
                    "headers": headers,
                    "rows": data_rows,
                }
            )

        return tables

    @staticmethod
    def _extract_lists(
        soup: BeautifulSoup,
    ) -> list[dict[str, object]]:
        """Extract ordered, unordered, and nested lists."""

        def parse_list(element: Tag) -> dict[str, object]:
            items: list[object] = []

            for item in element.find_all("li", recursive=False):
                nested_lists = item.find_all(
                    ["ul", "ol"],
                    recursive=False,
                )

                text_parts = []

                for text_node in item.find_all(string=True):
                    parent = text_node.parent
                    inside_nested_list = False

                    while parent is not None and parent is not item:
                        if parent.name in {"ul", "ol"}:
                            inside_nested_list = True
                            break

                        parent = parent.parent

                    if not inside_nested_list:
                        cleaned_text = str(text_node).strip()

                        if cleaned_text:
                            text_parts.append(cleaned_text)

                item_text = " ".join(text_parts)

                if nested_lists:
                    nested_items = [
                        parse_list(nested_list) for nested_list in nested_lists
                    ]

                    items.append(
                        {
                            "text": item_text,
                            "children": nested_items,
                        }
                    )

                elif item_text:
                    items.append(item_text)

            return {
                "type": element.name,
                "items": items,
            }

        top_level_lists = soup.find_all(
            ["ul", "ol"],
            recursive=True,
        )

        return [
            parse_list(element)
            for element in top_level_lists
            if element.parent is not None
            and element.parent.name not in {"ul", "ol", "li"}
        ]
