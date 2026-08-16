"""Boilerplate Stripper, Text-Density Scorer, and Semantic HTML-to-Markdown Cleanser."""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Set, Tuple

from nova.scraping.schemas import CleanedContent, HeadingItem, LinkItem, ScrapedDocument


class HTMLStructureParser(HTMLParser):
    """Parses HTML into a structured DOM-like tree of nodes for semantic extraction."""

    IGNORED_TAGS: Set[str] = {
        "script", "style", "noscript", "svg", "canvas", "iframe",
        "form", "button", "input", "select", "textarea", "nav",
        "header", "footer", "aside", "dialog",
    }

    BOILERPLATE_CLASS_KEYWORDS: Set[str] = {
        "cookie", "consent", "privacy-banner", "ad-banner", "advertisement",
        "popup", "modal", "sidebar-nav", "menu-nav", "breadcrumb",
        "footer-links", "social-share",
    }

    def __init__(self):
        super().__init__()
        self.root: Dict[str, Any] = {"tag": "root", "attrs": {}, "children": [], "parent": None}
        self.current = self.root
        self.page_title: str = ""
        self._in_title = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]):
        tag_lower = tag.lower()
        attr_dict = {k.lower(): (v or "") for k, v in attrs}

        if tag_lower == "title":
            self._in_title = True
            return

        # Filter out ignored tags or boilerplate container attributes
        classes_and_id = (attr_dict.get("class", "") + " " + attr_dict.get("id", "")).lower()
        is_boilerplate = any(kw in classes_and_id for kw in self.BOILERPLATE_CLASS_KEYWORDS)

        node = {
            "tag": tag_lower,
            "attrs": attr_dict,
            "children": [],
            "parent": self.current,
            "ignored": (tag_lower in self.IGNORED_TAGS or is_boilerplate),
        }
        self.current["children"].append(node)
        # Self-closing tags do not become current parent
        if tag_lower not in ("img", "br", "hr", "meta", "link", "input", "col"):
            self.current = node

    def handle_endtag(self, tag: str):
        tag_lower = tag.lower()
        if tag_lower == "title":
            self._in_title = False
            return

        curr = self.current
        while curr is not None and curr["tag"] != "root":
            if curr["tag"] == tag_lower:
                self.current = curr.get("parent") or self.root
                break
            curr = curr.get("parent")

    def handle_data(self, data: str):
        if self._in_title:
            self.page_title += data
            return

        if self.current and not self.current.get("ignored"):
            cleaned_text = html.unescape(data)
            if cleaned_text:
                self.current["children"].append(cleaned_text)


class TextDensityScorer:
    """Calculates text-to-tag ratio and link-density metrics to prune boilerplate clusters."""

    @staticmethod
    def calculate_density(node: Dict[str, Any]) -> Tuple[int, int, int]:
        """Returns (text_char_count, tag_count, link_char_count) for subtree."""
        if node.get("ignored"):
            return (0, 1, 0)

        text_chars = 0
        tag_count = 1
        link_chars = 0
        is_link = node.get("tag") == "a"

        for child in node.get("children", []):
            if isinstance(child, str):
                c_len = len(child.strip())
                text_chars += c_len
                if is_link:
                    link_chars += c_len
            elif isinstance(child, dict):
                c_text, c_tags, c_links = TextDensityScorer.calculate_density(child)
                text_chars += c_text
                tag_count += c_tags
                link_chars += c_links

        return (text_chars, tag_count, link_chars)

    @staticmethod
    def is_low_density_boilerplate(node: Dict[str, Any], link_density_threshold: float = 0.65) -> bool:
        """Determines if a structural container is predominantly link noise or sparse boilerplate."""
        tag = node.get("tag", "")
        # Do not prune tables, code blocks, lists or leaf text
        if tag in ("table", "thead", "tbody", "tr", "pre", "code", "p", "h1", "h2", "h3", "h4", "h5", "h6"):
            return False

        text_chars, tag_count, link_chars = TextDensityScorer.calculate_density(node)
        if text_chars == 0:
            return True

        link_density = link_chars / max(1, text_chars)
        # High link ratio across large clusters indicates navigation bars or side widget lists
        if link_density > link_density_threshold and tag_count > 3:
            return True

        return False


class ContentCleanser:
    """Extracts clean Markdown and structured entities from raw scraped HTML or text."""

    def __init__(self, link_density_threshold: float = 0.65):
        self.link_density_threshold = link_density_threshold

    def clean_document(self, document: ScrapedDocument) -> CleanedContent:
        """Process ScrapedDocument into CleanedContent with Markdown and extracted entities."""
        raw_content = document.raw_content or ""
        url = document.url

        if not raw_content.strip():
            return CleanedContent(
                url=url,
                title="",
                markdown_content="",
                plain_text="",
                extracted_headings=[],
                extracted_links=[],
                text_density_score=0.0,
                raw_char_count=0,
                cleaned_char_count=0,
            )

        if document.content_type.startswith("text/markdown") or document.source_type == "arxiv_paper":
            # Document is already Markdown formatted (e.g. arXiv summary)
            lines = [line.strip() for line in raw_content.splitlines()]
            plain = "\n".join(re.sub(r"[#*_`\[\]\(\)]", "", l) for l in lines if l)
            title = ""
            for l in lines:
                if l.startswith("# "):
                    title = l[2:].strip()
                    break
            return CleanedContent(
                url=url,
                title=title or "arXiv Paper",
                markdown_content=raw_content.strip(),
                plain_text=plain.strip(),
                raw_char_count=len(raw_content),
                cleaned_char_count=len(raw_content.strip()),
            )

        # Parse HTML
        parser = HTMLStructureParser()
        try:
            parser.feed(raw_content)
        except Exception:
            # Fallback if parser errors on broken markup
            pass

        title = parser.page_title.strip()
        headings: List[HeadingItem] = []
        links: List[LinkItem] = []

        markdown_chunks: List[str] = []
        self._render_node_to_markdown(parser.root, markdown_chunks, headings, links)

        full_markdown = "\n".join(markdown_chunks)
        full_markdown = self._normalize_markdown(full_markdown)

        # If title was not extracted from <title>, look for first # heading
        if not title and headings:
            title = headings[0].text

        # Generate normalized plain text
        plain_text = re.sub(r"\[([^\]]+)\]\([^\)]+\)", r"\1", full_markdown)
        plain_text = re.sub(r"[`*#_>|]", "", plain_text)
        plain_text = re.sub(r"\n{3,}", "\n\n", plain_text).strip()

        # Compute overall text density
        total_text_len = len(plain_text)
        raw_len = len(raw_content)
        density_score = total_text_len / max(1, raw_len)

        return CleanedContent(
            url=url,
            title=title or "Untitled Document",
            markdown_content=full_markdown,
            plain_text=plain_text,
            extracted_headings=headings,
            extracted_links=links,
            text_density_score=round(density_score, 4),
            raw_char_count=raw_len,
            cleaned_char_count=len(full_markdown),
        )

    def _render_node_to_markdown(
        self,
        node: Dict[str, Any],
        output: List[str],
        headings: List[HeadingItem],
        links: List[LinkItem],
    ) -> None:
        if node.get("ignored"):
            return

        if TextDensityScorer.is_low_density_boilerplate(node, self.link_density_threshold):
            return

        tag = node.get("tag", "")

        # Headings
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            level = int(tag[1])
            text = self._extract_text(node).strip()
            if text:
                headings.append(HeadingItem(level=level, text=text))
                prefix = "#" * level
                output.append(f"\n{prefix} {text}\n")
            return

        # Paragraphs
        elif tag == "p":
            text = self._render_inline(node, links).strip()
            if text:
                output.append(f"\n{text}\n")
            return

        # Preformatted code blocks
        elif tag == "pre":
            code_text = self._extract_raw_text(node).strip()
            if code_text:
                output.append(f"\n```\n{code_text}\n```\n")
            return

        # Blockquotes
        elif tag == "blockquote":
            text = self._render_inline(node, links).strip()
            if text:
                quoted = "\n".join(f"> {line}" for line in text.splitlines())
                output.append(f"\n{quoted}\n")
            return

        # Tables
        elif tag == "table":
            table_md = self._render_table(node, links)
            if table_md:
                output.append(f"\n{table_md}\n")
            return

        # Lists
        elif tag in ("ul", "ol"):
            list_md = self._render_list(node, tag == "ol", links)
            if list_md:
                output.append(f"\n{list_md}\n")
            return

        # Recursive traversal for containers (div, section, article, main, body, etc.)
        for child in node.get("children", []):
            if isinstance(child, dict):
                self._render_node_to_markdown(child, output, headings, links)
            elif isinstance(child, str):
                s = child.strip()
                if s:
                    output.append(s)

    def _render_inline(self, node: Dict[str, Any], links: List[LinkItem]) -> str:
        """Render inline elements (bold, italic, links, code, math)."""
        result = []
        for child in node.get("children", []):
            if isinstance(child, str):
                result.append(child)
            elif isinstance(child, dict):
                c_tag = child.get("tag", "")
                if child.get("ignored"):
                    continue

                if c_tag in ("b", "strong"):
                    inner = self._render_inline(child, links).strip()
                    if inner:
                        result.append(f"**{inner}**")
                elif c_tag in ("i", "em"):
                    inner = self._render_inline(child, links).strip()
                    if inner:
                        result.append(f"*{inner}*")
                elif c_tag == "code":
                    inner = self._extract_raw_text(child).strip()
                    if inner:
                        result.append(f"`{inner}`")
                elif c_tag == "a":
                    href = child.get("attrs", {}).get("href", "").strip()
                    inner = self._render_inline(child, links).strip()
                    if inner and href and not href.startswith("javascript:"):
                        links.append(LinkItem(url=href, text=inner))
                        result.append(f"[{inner}]({href})")
                    elif inner:
                        result.append(inner)
                elif c_tag in ("math", "annotation"):
                    math_text = self._extract_raw_text(child).strip()
                    if math_text:
                        result.append(f"${math_text}$")
                else:
                    result.append(self._render_inline(child, links))

        return "".join(result)

    def _render_table(self, table_node: Dict[str, Any], links: List[LinkItem]) -> str:
        """Render HTML table to Markdown table format."""
        rows: List[List[str]] = []

        def find_rows(curr_node: Dict[str, Any]):
            if curr_node.get("tag") == "tr":
                cells: List[str] = []
                for cell in curr_node.get("children", []):
                    if isinstance(cell, dict) and cell.get("tag") in ("th", "td"):
                        cell_text = self._render_inline(cell, links).strip().replace("\n", " ")
                        cells.append(cell_text or "-")
                if cells:
                    rows.append(cells)
            else:
                for c in curr_node.get("children", []):
                    if isinstance(c, dict):
                        find_rows(c)

        find_rows(table_node)
        if not rows:
            return ""

        # Normalize column widths
        max_cols = max(len(r) for r in rows)
        if max_cols == 0:
            return ""

        padded_rows = [r + ["-"] * (max_cols - len(r)) for r in rows]

        md_lines = []
        header = padded_rows[0]
        md_lines.append("| " + " | ".join(header) + " |")
        md_lines.append("| " + " | ".join(["---"] * max_cols) + " |")

        for data_row in padded_rows[1:]:
            md_lines.append("| " + " | ".join(data_row) + " |")

        return "\n".join(md_lines)

    def _render_list(self, list_node: Dict[str, Any], is_ordered: bool, links: List[LinkItem]) -> str:
        """Render ul/ol to Markdown list items."""
        items: List[str] = []
        idx = 1
        for child in list_node.get("children", []):
            if isinstance(child, dict) and child.get("tag") == "li":
                text = self._render_inline(child, links).strip()
                if text:
                    prefix = f"{idx}." if is_ordered else "*"
                    items.append(f"{prefix} {text}")
                    idx += 1
        return "\n".join(items)

    def _extract_text(self, node: Dict[str, Any]) -> str:
        """Extract all nested plain text."""
        parts = []
        for child in node.get("children", []):
            if isinstance(child, str):
                parts.append(child)
            elif isinstance(child, dict):
                parts.append(self._extract_text(child))
        return " ".join("".join(parts).split())

    def _extract_raw_text(self, node: Dict[str, Any]) -> str:
        """Extract raw text without whitespace collapsing (for code/pre)."""
        parts = []
        for child in node.get("children", []):
            if isinstance(child, str):
                parts.append(child)
            elif isinstance(child, dict):
                parts.append(self._extract_raw_text(child))
        return "".join(parts)

    def _normalize_markdown(self, text: str) -> str:
        """Clean redundant blank lines and spaces."""
        text = re.sub(r"\r\n|\r", "\n", text)
        text = re.sub(r"\n{3,}", "\n\n", text)
        lines = [l.rstrip() for l in text.splitlines()]
        return "\n".join(lines).strip()
