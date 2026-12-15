"""Tests for adaptive parser — PyMuPDF + OCR fallback."""

from unittest.mock import MagicMock, patch

import pytest

from vopa.v14.ingestion.adaptive_parser import (
    AdaptiveParser,
)

try:
    import fitz  # type: ignore # noqa: F401

    HAS_FITZ = True
except Exception:
    HAS_FITZ = False


class TestPageClassification:
    """Test page classification logic."""

    def test_text_page_above_threshold(self):
        parser = AdaptiveParser(min_text_threshold=50)
        page_texts = {1: "A" * 100, 2: "B" * 200}
        text_pages, scanned_pages = parser._classify_pages(page_texts)
        assert text_pages == [1, 2]
        assert scanned_pages == []

    def test_scanned_page_below_threshold(self):
        parser = AdaptiveParser(min_text_threshold=50)
        page_texts = {1: "Short", 2: "A" * 200}
        text_pages, scanned_pages = parser._classify_pages(page_texts)
        assert text_pages == [2]
        assert scanned_pages == [1]

    def test_empty_page_is_scanned(self):
        parser = AdaptiveParser(min_text_threshold=50)
        page_texts = {1: "", 2: "   "}
        text_pages, scanned_pages = parser._classify_pages(page_texts)
        assert text_pages == []
        assert scanned_pages == [1, 2]

    def test_configurable_threshold(self):
        parser = AdaptiveParser(min_text_threshold=10)
        page_texts = {1: "Hello World!"}  # 12 chars > 10
        text_pages, scanned_pages = parser._classify_pages(page_texts)
        assert text_pages == [1]
        assert scanned_pages == []

        parser2 = AdaptiveParser(min_text_threshold=20)
        text_pages2, scanned_pages2 = parser2._classify_pages(page_texts)
        assert text_pages2 == []
        assert scanned_pages2 == [1]


class TestOCRFallback:
    """Test OCR fallback behavior."""

    def test_ocr_not_available_graceful(self):
        """OCR not available → warning, no crash, empty result."""
        parser = AdaptiveParser(ocr_backend="local")
        # _ocr_mlx will return None (no MLX installed in test env)
        result = parser._ocr_pages("fake.pdf", [1, 2])
        # Should return empty dict (graceful degradation)
        assert isinstance(result, dict)

    def test_mock_ocr_backend(self):
        """Mock OCR backend returns empty strings for testing."""
        parser = AdaptiveParser(ocr_backend="mock")
        result = parser._ocr_pages("fake.pdf", [1, 3, 5])
        assert result == {1: "", 3: "", 5: ""}

    def test_mistral_backend_without_api_key_graceful(self, monkeypatch):
        """Mistral backend without API key should degrade gracefully."""
        monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
        parser = AdaptiveParser(ocr_backend="mistral")
        result = parser._ocr_pages("fake.pdf", [1, 2])
        assert result == {}

    def test_local_ocr_falls_back_to_mistral_when_configured(self, monkeypatch):
        """When local OCR is unavailable, fallback to Mistral if API key is present."""
        monkeypatch.setenv("MISTRAL_API_KEY", "test-key")
        monkeypatch.delenv("DOTSOCR_API_URL", raising=False)

        parser = AdaptiveParser(ocr_backend="local")
        with (
            patch.object(parser, "_ocr_mlx", return_value=None),
            patch.object(parser, "_ocr_mistral", return_value={1: "ocr text"}),
        ):
            result = parser._ocr_pages("fake.pdf", [1])
            assert result == {1: "ocr text"}

    def test_local_ocr_falls_back_to_dotsocr_when_mistral_missing(self, monkeypatch):
        """When local OCR is unavailable, fallback to dots.ocr HTTP if configured."""
        monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
        monkeypatch.setenv("DOTSOCR_API_URL", "http://localhost:9000")

        parser = AdaptiveParser(ocr_backend="local")
        with (
            patch.object(parser, "_ocr_mlx", return_value=None),
            patch.object(parser, "_ocr_via_dotsocr", return_value={2: "ocr http text"}),
        ):
            result = parser._ocr_pages("fake.pdf", [2])
            assert result == {2: "ocr http text"}


class TestBuildSections:
    """Test section building from page texts."""

    def test_builds_sections_from_pages(self):
        parser = AdaptiveParser()
        page_texts = {
            1: "First page content here.",
            2: "Second page content here.",
        }
        sections = parser._build_sections(page_texts)
        assert len(sections) == 2
        assert sections[0]["page"] == 1
        assert sections[1]["page"] == 2
        assert "First page" in sections[0]["content"]

    def test_skips_empty_pages(self):
        parser = AdaptiveParser()
        page_texts = {1: "Content", 2: "", 3: "   ", 4: "More content"}
        sections = parser._build_sections(page_texts)
        assert len(sections) == 2
        assert sections[0]["page"] == 1
        assert sections[1]["page"] == 4


class TestPyMuPDFExtractionFallback:
    """Test fallback extraction strategies for complex PDF pages."""

    def test_extract_page_text_uses_blocks_when_text_is_poor(self):
        parser = AdaptiveParser(min_text_threshold=50)
        mock_page = MagicMock()
        mock_page.get_text.side_effect = [
            "short",  # get_text("text", sort=True)
            [  # get_text("blocks", sort=True)
                (0, 0, 100, 10, "Blocco uno", 0, 0),
                (0, 11, 100, 20, "Blocco due", 1, 0),
            ],
        ]

        text = parser._extract_page_text(mock_page)
        assert "Blocco uno" in text
        assert "Blocco due" in text

    def test_extract_page_text_keeps_primary_when_rich(self):
        parser = AdaptiveParser(min_text_threshold=50)
        mock_page = MagicMock()
        rich_text = "Contenuto ricco " * 20
        mock_page.get_text.return_value = rich_text

        text = parser._extract_page_text(mock_page)
        assert text == rich_text


class TestParseReport:
    """Test parse report generation."""

    def test_report_counts(self):
        parser = AdaptiveParser(min_text_threshold=50)
        # Mock PyMuPDF extraction
        with patch.object(parser, "_extract_pymupdf") as mock_extract:
            mock_extract.return_value = {
                1: "A" * 100,  # text page
                2: "Short",  # scanned page
                3: "B" * 200,  # text page
            }
            result = parser.parse("test.pdf")
            report = parser.report

            assert report is not None
            assert report.total_pages == 3
            assert report.text_pages == 2
            assert report.scanned_pages == 1
            assert report.ocr_pages_attempted == 1
            assert report.ocr_pages_succeeded == 0
            assert report.ocr_pages_failed == 1
            assert len(report.per_page) == 3
            assert "parse_report" in result
            assert result["parse_report"]["total_pages"] == 3

    def test_report_time_tracked(self):
        parser = AdaptiveParser()
        with patch.object(parser, "_extract_pymupdf") as mock_extract:
            mock_extract.return_value = {1: "Content here for testing."}
            parser.parse("test.pdf")
            assert parser.report.time_seconds >= 0


class TestAdaptiveParserIntegration:
    """Integration tests with mocked PyMuPDF."""

    def test_all_text_pages(self):
        """PDF with all text pages → all PyMuPDF."""
        parser = AdaptiveParser(min_text_threshold=50)
        with patch.object(parser, "_extract_pymupdf") as mock_extract:
            mock_extract.return_value = {
                1: "Long text content for page one." * 5,
                2: "Long text content for page two." * 5,
            }
            result = parser.parse("test.pdf")
            assert len(result["sections"]) == 2
            assert parser.report.text_pages == 2
            assert parser.report.scanned_pages == 0

    def test_mixed_pdf(self):
        """PDF with text + scanned pages."""
        parser = AdaptiveParser(min_text_threshold=50)
        with patch.object(parser, "_extract_pymupdf") as mock_extract:
            mock_extract.return_value = {
                1: "Normal text content here." * 5,
                2: "",  # scanned
                3: "More normal text content." * 5,
            }
            result = parser.parse("test.pdf")
            assert parser.report.text_pages == 2
            assert parser.report.scanned_pages == 1
            # Sections should have 2 (empty page skipped)
            assert len(result["sections"]) == 2

    def test_page_range(self):
        """Only specified pages are parsed."""
        parser = AdaptiveParser()
        with patch.object(parser, "_extract_pymupdf") as mock_extract:
            mock_extract.return_value = {5: "Page 5 content.", 6: "Page 6 content."}
            result = parser.parse("test.pdf", page_range=(5, 6))
            mock_extract.assert_called_with("test.pdf", (5, 6))
            assert len(result["sections"]) == 2

    def test_raw_text_concatenated(self):
        """Raw text is concatenation of all page texts."""
        parser = AdaptiveParser()
        with patch.object(parser, "_extract_pymupdf") as mock_extract:
            mock_extract.return_value = {1: "Page one.", 2: "Page two."}
            result = parser.parse("test.pdf")
            assert "Page one." in result["raw_text"]
            assert "Page two." in result["raw_text"]

    def test_title_from_filename(self):
        """Title is extracted from filename."""
        parser = AdaptiveParser()
        with patch.object(parser, "_extract_pymupdf") as mock_extract:
            mock_extract.return_value = {1: "Content"}
            result = parser.parse("/path/to/my_document.pdf")
            assert result["title"] == "my_document"

    def test_non_pdf_delegates_to_docling_parser(self):
        """Adaptive parser should delegate non-PDF files to DoclingParser."""
        parser = AdaptiveParser()
        fake_result = {
            "title": "doc",
            "sections": [{"content": "ciao", "heading": "", "page": 1}],
            "raw_text": "ciao",
            "page_count": 1,
            "language": "it",
        }
        with patch(
            "vopa.v14.ingestion.docling_parser.DoclingParser.parse", return_value=fake_result
        ) as mock_parse:
            result = parser.parse("example.md")
            assert result["raw_text"] == "ciao"
            mock_parse.assert_called_once()

    def test_empty_pdf_text_falls_back_to_docling_parser(self):
        """If PDF extraction yields empty raw text, parser should fallback to Docling."""
        parser = AdaptiveParser()
        fallback = {
            "title": "fallback",
            "sections": [{"content": "testo recuperato", "heading": "", "page": 1}],
            "raw_text": "testo recuperato",
            "page_count": 1,
            "language": "it",
        }
        with (
            patch.object(parser, "_extract_pymupdf", return_value={1: ""}),
            patch(
                "vopa.v14.ingestion.docling_parser.DoclingParser.parse", return_value=fallback
            ) as mock_parse,
        ):
            result = parser.parse("empty.pdf")
            assert result["raw_text"] == "testo recuperato"
            mock_parse.assert_called_once()

    def test_scanned_pages_use_remote_ocr_backend(self):
        """Scanned pages should call dots.ocr backend when configured."""
        parser = AdaptiveParser(min_text_threshold=50, ocr_backend="http")

        with (
            patch.object(parser, "_extract_pymupdf") as mock_extract,
            patch("vopa.v14.ingestion.dotsocr_parser.DotsOCRParser.parse") as mock_parse,
        ):
            mock_extract.return_value = {
                1: "",  # scanned
                2: "A" * 120,  # text
            }
            mock_parse.return_value = {
                "raw_text": "OCR page one text",
                "sections": [{"content": "OCR page one text"}],
                "page_count": 1,
                "title": "test.pdf",
            }

            result = parser.parse("test.pdf")
            report = parser.report

            assert "OCR page one text" in result["raw_text"]
            assert report.ocr_available is True
            assert report.ocr_pages_attempted == 1
            assert report.ocr_pages_succeeded == 1
            assert report.ocr_pages_failed == 0
            methods = {p.page_num: p.method for p in report.per_page}
            assert methods[1] == "ocr"
            assert methods[2] == "pymupdf"

    def test_scanned_pages_unresolved_when_ocr_fails(self):
        """When remote OCR fails, scanned pages are reported as unresolved."""
        parser = AdaptiveParser(min_text_threshold=50, ocr_backend="http")

        with (
            patch.object(parser, "_extract_pymupdf") as mock_extract,
            patch("vopa.v14.ingestion.dotsocr_parser.DotsOCRParser.parse") as mock_parse,
        ):
            mock_extract.return_value = {
                1: "",  # scanned
                2: "A" * 120,  # text
            }
            mock_parse.side_effect = RuntimeError("upstream ocr error")

            parser.parse("test.pdf")
            report = parser.report

            assert report.ocr_available is False
            assert report.ocr_pages_attempted == 1
            assert report.ocr_pages_succeeded == 0
            assert report.ocr_pages_failed == 1
            methods = {p.page_num: p.method for p in report.per_page}
            assert methods[1] == "scanned_unresolved"


class TestAdaptiveParserRealPdf:
    """Real PDF fixtures (generated in tmp_path) for scanned/mixed behavior."""

    @pytest.mark.skipif(not HAS_FITZ, reason="PyMuPDF not installed")
    def test_real_pdf_scanned_only(self, tmp_path):
        import fitz

        pdf_path = tmp_path / "scanned_only.pdf"
        doc = fitz.open()
        doc.new_page()  # blank page => scanned by threshold
        doc.save(str(pdf_path))
        doc.close()

        parser = AdaptiveParser(min_text_threshold=10, ocr_backend="mock")
        result = parser.parse(str(pdf_path))
        report = parser.report

        assert result["page_count"] == 1
        assert report.scanned_pages == 1
        assert report.text_pages == 0
        assert report.ocr_pages_attempted == 1
        assert report.ocr_pages_succeeded == 1

    @pytest.mark.skipif(not HAS_FITZ, reason="PyMuPDF not installed")
    def test_real_pdf_mixed_pages(self, tmp_path):
        import fitz

        pdf_path = tmp_path / "mixed.pdf"
        doc = fitz.open()
        page1 = doc.new_page()
        page1.insert_text((72, 72), "This is a text page with enough content to exceed threshold.")
        doc.new_page()  # blank page => scanned
        doc.save(str(pdf_path))
        doc.close()

        parser = AdaptiveParser(min_text_threshold=20, ocr_backend="mock")
        parser.parse(str(pdf_path))
        report = parser.report

        assert report.total_pages == 2
        assert report.text_pages == 1
        assert report.scanned_pages == 1
        assert report.ocr_pages_attempted == 1
        assert report.ocr_pages_succeeded == 1
