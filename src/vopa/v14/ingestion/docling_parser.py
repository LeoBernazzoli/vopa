"""Document parser using IBM Docling for structure preservation.

Implements DocumentParserProtocol. Falls back to plain text parsing
if Docling is not installed or the file format is unsupported.
"""

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

# Supported extensions
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".md", ".html", ".pptx", ".txt"}


def _read_text_file(filepath: str) -> str:
    """Read a text file with robust encoding detection.

    Tries UTF-8 first, then UTF-8-BOM, then uses charset_normalizer
    to detect the actual encoding and re-decode correctly.
    Preserves accented characters (à, è, ì, ò, ù, etc.).
    """
    # Try UTF-8 first (most common)
    try:
        with open(filepath, encoding="utf-8") as f:
            return f.read()
    except UnicodeDecodeError:
        pass

    # Try UTF-8 with BOM
    try:
        with open(filepath, encoding="utf-8-sig") as f:
            return f.read()
    except UnicodeDecodeError:
        pass

    # Detect encoding from raw bytes
    with open(filepath, "rb") as f:
        raw = f.read()

    try:
        from charset_normalizer import from_bytes

        result = from_bytes(raw).best()
        if result is not None:
            return str(result)
    except ImportError:
        pass

    # Last resort: latin-1 (never fails, but may produce wrong chars)
    return raw.decode("latin-1")


class DoclingParser:
    """Document parser using IBM Docling for structure preservation.

    Implements DocumentParserProtocol.
    Handles PDF, DOCX, MD, HTML, PPTX, TXT.
    Falls back to plain text if Docling is not available.
    """

    def __init__(self) -> None:
        self._docling_available = False
        try:
            from docling.document_converter import DocumentConverter

            self._converter_class = DocumentConverter
            self._docling_available = True
        except ImportError:
            logger.warning("Docling not installed — falling back to plain text parsing")

    def parse(self, filepath: str) -> dict[str, Any]:
        """Parse a document preserving structure.

        Returns dict with keys:
        - title: str
        - sections: list[dict] with keys: content, heading, page, level, tables
        - raw_text: str
        - page_count: int
        - language: str (auto-detected)
        """
        ext = os.path.splitext(filepath)[1].lower()

        if ext not in SUPPORTED_EXTENSIONS:
            logger.warning(f"Unsupported extension {ext}, falling back to plain text")
            return self._parse_plain_text(filepath)

        if self._docling_available and ext != ".txt":
            try:
                return self._parse_with_docling(filepath)
            except Exception as e:
                logger.warning(f"Docling failed for {filepath}: {e}, falling back to plain text")
                return self._parse_plain_text(filepath)

        return self._parse_plain_text(filepath)

    def _parse_with_docling(self, filepath: str) -> dict[str, Any]:
        """Parse using Docling converter."""
        converter = self._converter_class()
        result = converter.convert(filepath)
        doc = result.document

        # Extract title
        title = ""
        if hasattr(doc, "title") and doc.title:
            title = str(doc.title)
        elif hasattr(doc, "name") and doc.name:
            title = str(doc.name)
        else:
            title = os.path.splitext(os.path.basename(filepath))[0]

        # Extract sections from document structure
        sections: list[dict[str, Any]] = []
        raw_text_parts: list[str] = []

        # Docling provides structured elements
        if hasattr(doc, "texts") and doc.texts:
            current_heading = ""
            current_level = 1
            current_content_parts: list[str] = []
            current_page = 1

            for item in doc.texts:
                text = str(item.text) if hasattr(item, "text") else str(item)
                raw_text_parts.append(text)

                # Detect if this is a heading
                is_heading = False
                level = 1
                if hasattr(item, "label"):
                    label = str(item.label).lower()
                    if "heading" in label or "title" in label:
                        is_heading = True
                        # Try to extract heading level
                        for i in range(6, 0, -1):
                            if str(i) in label:
                                level = i
                                break

                page = 1
                if hasattr(item, "prov") and item.prov:
                    for p in item.prov:
                        if hasattr(p, "page_no"):
                            page = p.page_no
                            break

                if is_heading:
                    # Save previous section
                    if current_content_parts:
                        sections.append(
                            {
                                "content": "\n".join(current_content_parts),
                                "heading": current_heading,
                                "page": current_page,
                                "level": current_level,
                                "tables": [],
                            }
                        )
                    current_heading = text
                    current_level = level
                    current_page = page
                    current_content_parts = []
                else:
                    current_content_parts.append(text)

            # Flush last section
            if current_content_parts:
                sections.append(
                    {
                        "content": "\n".join(current_content_parts),
                        "heading": current_heading,
                        "page": current_page,
                        "level": current_level,
                        "tables": [],
                    }
                )

        # Extract tables
        if hasattr(doc, "tables") and doc.tables:
            for table in doc.tables:
                table_data = {"rows": []}
                if hasattr(table, "data"):
                    for row in table.data:
                        table_data["rows"].append([str(cell) for cell in row])
                # Attach table to closest section
                if sections:
                    sections[-1]["tables"].append(table_data)

        # Determine page count
        page_count = 1
        if hasattr(doc, "pages") and doc.pages:
            page_count = len(doc.pages)
        elif sections:
            page_count = max(s["page"] for s in sections)

        # Auto-detect language (simple heuristic)
        raw_text = "\n".join(raw_text_parts)
        language = self._detect_language(raw_text)

        # If no sections found, create one from raw text
        if not sections and raw_text:
            sections = [
                {
                    "content": raw_text,
                    "heading": title,
                    "page": 1,
                    "level": 1,
                    "tables": [],
                }
            ]

        return {
            "title": title,
            "sections": sections,
            "raw_text": raw_text,
            "page_count": page_count,
            "language": language,
        }

    def _parse_plain_text(self, filepath: str) -> dict[str, Any]:
        """Fallback: parse as plain text with basic section detection."""
        content = _read_text_file(filepath)

        title = os.path.splitext(os.path.basename(filepath))[0]
        sections = self._split_into_sections(content)
        language = self._detect_language(content)

        return {
            "title": title,
            "sections": sections,
            "raw_text": content,
            "page_count": 1,
            "language": language,
        }

    @staticmethod
    def _split_into_sections(text: str) -> list[dict[str, Any]]:
        """Split text into sections based on markdown-style headings."""
        sections: list[dict[str, Any]] = []
        current_heading = ""
        current_level = 1
        current_parts: list[str] = []

        for line in text.split("\n"):
            stripped = line.strip()
            # Detect markdown headings
            if stripped.startswith("#"):
                # Save previous section
                if current_parts:
                    sections.append(
                        {
                            "content": "\n".join(current_parts),
                            "heading": current_heading,
                            "page": 1,
                            "level": current_level,
                            "tables": [],
                        }
                    )
                    current_parts = []
                # Count heading level
                level = 0
                for ch in stripped:
                    if ch == "#":
                        level += 1
                    else:
                        break
                current_heading = stripped.lstrip("# ").strip()
                current_level = level
            else:
                if stripped:
                    current_parts.append(stripped)

        # Flush last section
        if current_parts:
            sections.append(
                {
                    "content": "\n".join(current_parts),
                    "heading": current_heading,
                    "page": 1,
                    "level": current_level,
                    "tables": [],
                }
            )

        # If no sections found, create one
        if not sections and text.strip():
            sections.append(
                {
                    "content": text.strip(),
                    "heading": "",
                    "page": 1,
                    "level": 1,
                    "tables": [],
                }
            )

        return sections

    @staticmethod
    def _detect_language(text: str) -> str:
        """Simple language detection based on common words."""
        text_lower = text.lower()
        # Italian markers
        it_markers = [
            "è",
            "della",
            "delle",
            "questo",
            "questa",
            "sono",
            "essere",
            "anche",
            "perché",
            "quando",
        ]
        en_markers = [
            "the",
            "and",
            "this",
            "that",
            "with",
            "from",
            "have",
            "been",
            "which",
            "their",
        ]

        it_count = sum(1 for m in it_markers if f" {m} " in f" {text_lower} ")
        en_count = sum(1 for m in en_markers if f" {m} " in f" {text_lower} ")

        return "it" if it_count > en_count else "en"
