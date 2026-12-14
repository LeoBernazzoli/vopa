"""Convert between HTML content and the structured document JSON model."""

from __future__ import annotations

import uuid
from html.parser import HTMLParser


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


# ---------------------------------------------------------------------------
# HTML → Document JSON
# ---------------------------------------------------------------------------

_HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4", "h5", "h6"})
_PARA_TAGS = frozenset({"p", "ul", "ol", "pre", "table", "div"})
_VOID_TAGS = frozenset(
    {
        "area",
        "base",
        "br",
        "col",
        "embed",
        "hr",
        "img",
        "input",
        "link",
        "meta",
        "param",
        "source",
        "track",
        "wbr",
    }
)


class _TopLevelParser(HTMLParser):
    """Parse HTML and extract top-level elements as document blocks."""

    def __init__(self) -> None:
        super().__init__()
        self.blocks: list[dict] = []
        self._depth = 0
        self._tag_stack: list[str] = []
        self._current_tag: str | None = None
        self._current_content: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self._depth == 0:
            self._current_tag = tag
            self._current_content = []
            self._tag_stack = [tag]
            # For img at top level, capture as figure immediately
            if tag == "img":
                attr_dict = dict(attrs)
                self.blocks.append(
                    {
                        "id": _new_id(),
                        "type": "figure",
                        "src": attr_dict.get("src", ""),
                        "caption": "",
                        "alt": attr_dict.get("alt", ""),
                    }
                )
                self._current_tag = None
                return
            if tag == "figure":
                self._depth = 1
                return
            self._depth = 1
        else:
            # Rebuild inner HTML
            attrs_str = ""
            for name, value in attrs:
                if value is None:
                    attrs_str += f" {name}"
                else:
                    attrs_str += f' {name}="{value}"'
            self._current_content.append(f"<{tag}{attrs_str}>")
            # Void elements have no end tag — don't increment depth
            if tag not in _VOID_TAGS:
                self._depth += 1

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        """Handle XHTML self-closing tags like <br/> — same as starttag for void elements."""
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag: str) -> None:
        if self._depth <= 0:
            return
        # Ignore stray end tags for void elements
        if tag in _VOID_TAGS:
            return
        self._depth -= 1
        if self._depth == 0:
            inner = "".join(self._current_content).strip()
            self._finalize_block(self._current_tag, inner)
            self._current_tag = None
            self._current_content = []
        else:
            self._current_content.append(f"</{tag}>")

    def handle_data(self, data: str) -> None:
        if self._depth > 0:
            self._current_content.append(data)

    def handle_entityref(self, name: str) -> None:
        if self._depth > 0:
            self._current_content.append(f"&{name};")

    def handle_charref(self, name: str) -> None:
        if self._depth > 0:
            self._current_content.append(f"&#{name};")

    def _finalize_block(self, tag: str | None, inner: str) -> None:
        if tag is None:
            return

        if tag in _HEADING_TAGS:
            level = int(tag[1])
            self.blocks.append(
                {
                    "id": _new_id(),
                    "type": "heading",
                    "level": level,
                    "text": inner,
                }
            )
        elif tag == "blockquote":
            self.blocks.append(
                {
                    "id": _new_id(),
                    "type": "callout",
                    "html": inner,
                }
            )
        elif tag == "figure":
            # Parse figure content for img and figcaption
            src, alt, caption = "", "", ""
            fig_parser = _FigureParser()
            fig_parser.feed(inner)
            src = fig_parser.src
            alt = fig_parser.alt
            caption = fig_parser.caption
            self.blocks.append(
                {
                    "id": _new_id(),
                    "type": "figure",
                    "src": src,
                    "caption": caption,
                    "alt": alt,
                }
            )
        elif tag in _PARA_TAGS:
            self.blocks.append(
                {
                    "id": _new_id(),
                    "type": "paragraph",
                    "html": inner,
                    "outer_tag": tag,
                }
            )
        else:
            # Fallback: wrap unknown tags as paragraph/div
            self.blocks.append(
                {
                    "id": _new_id(),
                    "type": "paragraph",
                    "html": inner,
                    "outer_tag": "div",
                }
            )


class _FigureParser(HTMLParser):
    """Extract src/alt from img and caption from figcaption inside a figure."""

    def __init__(self) -> None:
        super().__init__()
        self.src = ""
        self.alt = ""
        self.caption = ""
        self._in_caption = False
        self._caption_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "img":
            attr_dict = dict(attrs)
            self.src = attr_dict.get("src", "")
            self.alt = attr_dict.get("alt", "")
        elif tag == "figcaption":
            self._in_caption = True

    def handle_endtag(self, tag: str) -> None:
        if tag == "figcaption":
            self._in_caption = False
            self.caption = "".join(self._caption_parts).strip()

    def handle_data(self, data: str) -> None:
        if self._in_caption:
            self._caption_parts.append(data)


def html_to_document_json(html: str) -> dict:
    """Convert an HTML string to the structured document JSON format.

    Returns a dict with {"version": 1, "blocks": [...]}.
    """
    parser = _TopLevelParser()
    parser.feed(html)
    return {"version": 1, "blocks": parser.blocks}


# ---------------------------------------------------------------------------
# Document JSON → HTML
# ---------------------------------------------------------------------------


def document_json_to_html(doc: dict) -> str:
    """Convert a structured document JSON dict back to an HTML string.

    Accepts a dict with {"version": 1, "blocks": [...]}.
    Returns an HTML string.
    """
    parts: list[str] = []

    for block in doc.get("blocks", []):
        btype = block.get("type")
        if btype == "heading":
            level = block.get("level", 2)
            parts.append(f"<h{level}>{block.get('text', '')}</h{level}>")
        elif btype == "paragraph":
            tag = block.get("outer_tag", "p")
            parts.append(f"<{tag}>{block.get('html', '')}</{tag}>")
        elif btype == "callout":
            parts.append(f"<blockquote>{block.get('html', '')}</blockquote>")
        elif btype == "figure":
            src = block.get("src", "")
            alt = block.get("alt", "")
            caption = block.get("caption", "")
            cap_html = f"<figcaption>{caption}</figcaption>" if caption else ""
            parts.append(f'<figure><img src="{src}" alt="{alt}">{cap_html}</figure>')

    return "\n".join(parts)


def document_json_to_markdown(doc: dict) -> str:
    """Convert structured document JSON into a markdown-friendly string.

    This is intentionally conservative: paragraph-like blocks are rendered as
    inline HTML so the resolved editor view can survive save/reload/export even
    when the block model is richer than plain markdown.
    """
    parts: list[str] = []

    for block in doc.get("blocks", []):
        btype = block.get("type")
        if btype == "heading":
            level = max(1, min(int(block.get("level", 2) or 2), 6))
            parts.append(f"{'#' * level} {block.get('text', '')}".rstrip())
        elif btype == "paragraph":
            tag = block.get("outer_tag", "p")
            parts.append(f"<{tag}>{block.get('html', '')}</{tag}>")
        elif btype == "callout":
            parts.append(f"<blockquote>{block.get('html', '')}</blockquote>")
        elif btype == "figure":
            alt = block.get("alt", "") or ""
            src = block.get("src", "") or ""
            caption = block.get("caption", "") or ""
            parts.append(f"![{alt}]({src})".rstrip())
            if caption:
                parts.append(caption)

    rendered = "\n\n".join(part for part in parts if part).strip()
    return f"{rendered}\n" if rendered else ""
