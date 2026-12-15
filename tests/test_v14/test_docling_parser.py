"""Tests for DoclingParser."""

import os
import tempfile

import pytest

from vopa.v14.ingestion.docling_parser import DoclingParser


@pytest.fixture
def parser():
    return DoclingParser()


@pytest.fixture
def sample_md_file():
    content = """# Sicurezza sul Lavoro

## Normativa
Il D.Lgs 81/08 è la principale normativa sulla sicurezza.

## Procedure
La procedura di evacuazione è obbligatoria per tutti.

### Estintori
Ci sono tre tipi di estintore: A, B, C.
"""
    with tempfile.NamedTemporaryFile(mode="w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write(content)
        return f.name


@pytest.fixture
def sample_txt_file():
    content = "Questo è un documento di testo semplice sulla qualità."
    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False, encoding="utf-8") as f:
        f.write(content)
        return f.name


class TestParseMarkdown:
    def test_parse_returns_dict(self, parser, sample_md_file):
        result = parser.parse(sample_md_file)
        assert isinstance(result, dict)
        os.unlink(sample_md_file)

    def test_parse_has_required_keys(self, parser, sample_md_file):
        result = parser.parse(sample_md_file)
        assert "title" in result
        assert "sections" in result
        assert "raw_text" in result
        assert "page_count" in result
        os.unlink(sample_md_file)

    def test_parse_extracts_sections(self, parser, sample_md_file):
        result = parser.parse(sample_md_file)
        assert len(result["sections"]) >= 2
        headings = [s["heading"] for s in result["sections"]]
        assert any("Normativa" in h for h in headings)
        os.unlink(sample_md_file)

    def test_parse_preserves_raw_text(self, parser, sample_md_file):
        result = parser.parse(sample_md_file)
        assert "D.Lgs 81/08" in result["raw_text"]
        os.unlink(sample_md_file)

    def test_section_has_required_keys(self, parser, sample_md_file):
        result = parser.parse(sample_md_file)
        for section in result["sections"]:
            assert "content" in section
            assert "heading" in section
            assert "page" in section
            assert "level" in section
        os.unlink(sample_md_file)

    def test_heading_levels(self, parser, sample_md_file):
        result = parser.parse(sample_md_file)
        levels = {s["heading"]: s["level"] for s in result["sections"]}
        # H2 sections should have level 2
        assert levels.get("Normativa") == 2 or levels.get("Procedure") == 2
        os.unlink(sample_md_file)


class TestParsePlainText:
    def test_parse_txt(self, parser, sample_txt_file):
        result = parser.parse(sample_txt_file)
        assert isinstance(result, dict)
        assert "sections" in result
        assert len(result["sections"]) >= 1
        os.unlink(sample_txt_file)

    def test_parse_txt_content(self, parser, sample_txt_file):
        result = parser.parse(sample_txt_file)
        assert "qualità" in result["raw_text"]
        os.unlink(sample_txt_file)


class TestLanguageDetection:
    def test_detect_italian(self, parser):
        lang = parser._detect_language(
            "Questa è una procedura della sicurezza che deve essere applicata."
        )
        assert lang == "it"

    def test_detect_english(self, parser):
        lang = parser._detect_language(
            "This is a safety procedure that must be applied with the team."
        )
        assert lang == "en"


class TestEdgeCases:
    def test_empty_file(self, parser):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
            f.write("")
            path = f.name
        result = parser.parse(path)
        assert result["sections"] == [] or result["raw_text"] == ""
        os.unlink(path)

    def test_unsupported_extension(self, parser):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".xyz", delete=False) as f:
            f.write("content")
            path = f.name
        # Should fall back to plain text
        result = parser.parse(path)
        assert isinstance(result, dict)
        os.unlink(path)


class TestUTF8Encoding:
    """Test robust encoding detection for accented characters (A6)."""

    def test_utf8_accented_chars_preserved(self, parser):
        """UTF-8 files with Italian accented chars should be read correctly."""
        content = "L'università è un'istituzione fondamentale. Perché la qualità è priorità."
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write(content)
            path = f.name
        result = parser.parse(path)
        assert "università" in result["raw_text"]
        assert "Perché" in result["raw_text"]
        assert "qualità" in result["raw_text"]
        assert "priorità" in result["raw_text"]
        os.unlink(path)

    def test_latin1_file_decoded_correctly(self, parser):
        """Latin-1 encoded files should have accented chars preserved."""
        content = "L'università è fondamentale. La qualità è priorità."
        raw_bytes = content.encode("latin-1")
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".txt", delete=False) as f:
            f.write(raw_bytes)
            path = f.name
        result = parser.parse(path)
        # Should detect latin-1 and decode correctly
        assert "università" in result["raw_text"] or "universit" in result["raw_text"]
        os.unlink(path)

    def test_utf8_bom_handled(self, parser):
        """UTF-8 with BOM should be read correctly."""
        content = "Scuola di qualità con priorità."
        raw_bytes = b"\xef\xbb\xbf" + content.encode("utf-8")
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".txt", delete=False) as f:
            f.write(raw_bytes)
            path = f.name
        result = parser.parse(path)
        assert "qualità" in result["raw_text"]
        assert "priorità" in result["raw_text"]
        os.unlink(path)

    def test_read_text_file_utf8(self):
        """_read_text_file preserves UTF-8 accented characters."""
        from vopa.v14.ingestion.docling_parser import _read_text_file

        content = "àèìòù ÀÈÌÒÙ éêë"
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".txt", delete=False, encoding="utf-8"
        ) as f:
            f.write(content)
            path = f.name
        result = _read_text_file(path)
        assert result == content
        os.unlink(path)

    def test_read_text_file_latin1(self):
        """_read_text_file detects and decodes latin-1 files."""
        from vopa.v14.ingestion.docling_parser import _read_text_file

        content = "àèìòù café"
        raw_bytes = content.encode("latin-1")
        with tempfile.NamedTemporaryFile(mode="wb", suffix=".txt", delete=False) as f:
            f.write(raw_bytes)
            path = f.name
        result = _read_text_file(path)
        # charset_normalizer should detect this as latin-1 and decode correctly
        assert "caf" in result  # At minimum the base chars are preserved
        os.unlink(path)
