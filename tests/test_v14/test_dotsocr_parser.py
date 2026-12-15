"""Tests for DotsOCRParser."""

from types import SimpleNamespace

import httpx
import pytest

from vopa.v14.ingestion.dotsocr_parser import CATEGORY_ZONE_MAP, DotsOCRParser
from vopa.v14.models.enums import ZoneType

# --- Fixture data ---

MOCK_PAGES = [
    {
        "page_no": 0,
        "cells": [
            {"bbox": [0, 0, 100, 20], "category": "Title", "text": "La civiltà comunale"},
            {
                "bbox": [0, 30, 100, 50],
                "category": "Text",
                "text": "Nel XIII secolo le città dell'Italia centro-settentrionale...",
            },
            {
                "bbox": [0, 60, 100, 80],
                "category": "Text",
                "text": "I comuni si svilupparono come centri autonomi...",
            },
            {
                "bbox": [0, 90, 100, 110],
                "category": "Section-header",
                "text": "Le istituzioni comunali",
            },
            {
                "bbox": [0, 120, 100, 140],
                "category": "Text",
                "text": "Il governo del comune era affidato...",
            },
            {"bbox": [0, 150, 100, 170], "category": "Footnote", "text": "130-31 Ora..."},
            {"bbox": [0, 180, 100, 200], "category": "Page-footer", "text": "Pagina 126"},
        ],
    },
    {
        "page_no": 1,
        "cells": [
            {"bbox": [0, 0, 100, 20], "category": "Page-header", "text": "Capitolo 5"},
            {
                "bbox": [0, 30, 100, 50],
                "category": "Text",
                "text": "Le corporazioni delle arti e dei mestieri...",
            },
            {
                "bbox": [0, 60, 100, 80],
                "category": "Caption",
                "text": "Figura 1: Mappa dei comuni italiani",
            },
            {"bbox": [0, 90, 100, 110], "category": "Picture", "text": ""},
        ],
    },
]


class TestCategoryZoneMapping:
    def test_category_zone_mapping_all_categories(self):
        """Verify all 13 dots.ocr categories map to a ZoneType."""
        expected_categories = [
            "Text",
            "List-item",
            "Section-header",
            "Title",
            "Footnote",
            "Caption",
            "Page-header",
            "Page-footer",
            "Table",
            "Formula",
            "Picture",
            "Other",
            "Unknown",
        ]
        assert len(expected_categories) == 13
        for cat in expected_categories:
            assert cat in CATEGORY_ZONE_MAP, f"Missing category: {cat}"
            assert isinstance(CATEGORY_ZONE_MAP[cat], ZoneType)

        # Verify specific mappings
        assert CATEGORY_ZONE_MAP["Text"] == ZoneType.MAIN_CONTENT
        assert CATEGORY_ZONE_MAP["Section-header"] == ZoneType.HEADING
        assert CATEGORY_ZONE_MAP["Title"] == ZoneType.HEADING
        assert CATEGORY_ZONE_MAP["Page-header"] == ZoneType.SKIP
        assert CATEGORY_ZONE_MAP["Page-footer"] == ZoneType.SKIP
        assert CATEGORY_ZONE_MAP["Picture"] == ZoneType.SKIP
        assert CATEGORY_ZONE_MAP["Table"] == ZoneType.TABLE
        assert CATEGORY_ZONE_MAP["Formula"] == ZoneType.FORMULA
        assert CATEGORY_ZONE_MAP["Footnote"] == ZoneType.FOOTNOTE
        assert CATEGORY_ZONE_MAP["Caption"] == ZoneType.CAPTION


class TestDotsOCRParser:
    def test_mock_backend_returns_correct_structure(self):
        """Mock data produces valid DocumentParserProtocol dict."""
        parser = DotsOCRParser(backend="mock", mock_data=MOCK_PAGES)
        result = parser.parse("test.pdf")

        assert "title" in result
        assert "sections" in result
        assert "raw_text" in result
        assert "page_count" in result
        assert isinstance(result["sections"], list)
        assert isinstance(result["raw_text"], str)
        assert result["page_count"] == 2
        assert result["title"] == "La civiltà comunale"

    def test_section_grouping_consecutive_text_cells_merge(self):
        """Consecutive Text cells become one section."""
        parser = DotsOCRParser(backend="mock", mock_data=MOCK_PAGES)
        result = parser.parse("test.pdf")

        # The first two Text cells (before the Section-header) should merge
        # into a single section under the Title heading
        first_section = result["sections"][0]
        assert "Nel XIII secolo" in first_section["content"]
        assert "I comuni si svilupparono" in first_section["content"]
        assert first_section["_zone"] == "main_content"

    def test_heading_attachment_propagates_to_following_sections(self):
        """Section-header propagates to following sections."""
        parser = DotsOCRParser(backend="mock", mock_data=MOCK_PAGES)
        result = parser.parse("test.pdf")

        # After "Le istituzioni comunali" heading, the next text section
        # should carry that heading
        heading_sections = [
            s for s in result["sections"] if s["heading"] == "Le istituzioni comunali"
        ]
        assert len(heading_sections) >= 1
        text_section = [s for s in heading_sections if s["_zone"] == "main_content"]
        assert len(text_section) >= 1
        assert "Il governo del comune" in text_section[0]["content"]

    def test_page_range_filtering(self):
        """Verify page_count in output matches input pages."""
        parser = DotsOCRParser(backend="mock", mock_data=MOCK_PAGES)
        result = parser.parse("test.pdf")
        assert result["page_count"] == 2

        single_page = DotsOCRParser(backend="mock", mock_data=[MOCK_PAGES[0]])
        result_single = single_page.parse("test.pdf")
        assert result_single["page_count"] == 1

    def test_empty_page_returns_empty_sections(self):
        """Empty pages list returns empty sections."""
        parser = DotsOCRParser(backend="mock", mock_data=[])
        result = parser.parse("test.pdf")

        assert result["sections"] == []
        assert result["raw_text"] == ""
        assert result["page_count"] == 0
        assert result["title"] == "test.pdf"

    def test_skip_zones_filtered(self):
        """Page-header, Page-footer, and Picture cells are filtered out."""
        parser = DotsOCRParser(backend="mock", mock_data=MOCK_PAGES)
        result = parser.parse("test.pdf")

        all_content = " ".join(s["content"] for s in result["sections"])
        # Page-footer "Pagina 126" should not appear
        assert "Pagina 126" not in all_content
        # Page-header "Capitolo 5" should not appear
        assert "Capitolo 5" not in all_content
        # No section should have _zone == "skip"
        assert all(s["_zone"] != "skip" for s in result["sections"])

    def test_footnote_caption_get_own_sections(self):
        """Footnotes and Captions become separate sections with correct _zone."""
        parser = DotsOCRParser(backend="mock", mock_data=MOCK_PAGES)
        result = parser.parse("test.pdf")

        footnotes = [s for s in result["sections"] if s["_zone"] == "footnote"]
        assert len(footnotes) == 1
        assert "130-31 Ora" in footnotes[0]["content"]

        captions = [s for s in result["sections"] if s["_zone"] == "caption"]
        assert len(captions) == 1
        assert "Figura 1" in captions[0]["content"]


class TestDotsOCRHTTPBackend:
    def test_http_backend_accepts_pages_dict(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        def fake_post(url, data, files, headers, timeout):
            payload = {"pages": MOCK_PAGES}
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: payload,
            )

        monkeypatch.setattr("vopa.v14.ingestion.dotsocr_parser.httpx.post", fake_post)
        parser = DotsOCRParser(backend="vllm", api_url="http://localhost:18000")
        result = parser.parse(str(test_file), page_range=(1, 2))
        assert result["page_count"] == 2
        assert "sections" in result

    def test_http_backend_accepts_result_pages(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        def fake_post(url, data, files, headers, timeout):
            payload = {"result": {"pages": MOCK_PAGES}}
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: payload,
            )

        monkeypatch.setattr("vopa.v14.ingestion.dotsocr_parser.httpx.post", fake_post)
        parser = DotsOCRParser(backend="http", api_url="http://localhost:18000/parse")
        result = parser.parse(str(test_file))
        assert result["page_count"] == 2

    def test_http_backend_retries_on_503_then_succeeds(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        attempts = {"count": 0}

        class FakeResponse:
            def __init__(self, status_code, payload=None, text=""):
                self.status_code = status_code
                self._payload = payload or {}
                self.text = text

            def raise_for_status(self):
                if self.status_code >= 400:
                    request = httpx.Request("POST", "http://localhost:18000/parse")
                    response = httpx.Response(self.status_code, request=request, text=self.text)
                    raise httpx.HTTPStatusError(
                        "upstream error",
                        request=request,
                        response=response,
                    )

            def json(self):
                return self._payload

        def fake_post(url, data, files, headers, timeout):
            attempts["count"] += 1
            if attempts["count"] == 1:
                return FakeResponse(503, text="temporary outage")
            return FakeResponse(200, payload={"pages": MOCK_PAGES})

        monkeypatch.setattr("vopa.v14.ingestion.dotsocr_parser.httpx.post", fake_post)
        monkeypatch.setattr("vopa.v14.ingestion.dotsocr_parser.time.sleep", lambda *_: None)

        parser = DotsOCRParser(
            backend="http",
            api_url="http://localhost:18000",
            max_retries=2,
            retry_backoff_seconds=0.01,
        )
        result = parser.parse(str(test_file))
        assert result["page_count"] == 2
        assert attempts["count"] == 2

    def test_http_backend_invalid_payload_has_clear_error(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        def fake_post(url, data, files, headers, timeout):
            payload = {"unexpected": "shape"}
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: payload,
            )

        monkeypatch.setattr("vopa.v14.ingestion.dotsocr_parser.httpx.post", fake_post)
        parser = DotsOCRParser(backend="http", api_url="http://localhost:18000/parse")

        with pytest.raises(ValueError, match="missing valid pages list"):
            parser.parse(str(test_file))

    def test_http_backend_request_error_has_clear_message(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        def fake_post(url, data, files, headers, timeout):
            request = httpx.Request("POST", url)
            raise httpx.RequestError("network down", request=request)

        monkeypatch.setattr("vopa.v14.ingestion.dotsocr_parser.httpx.post", fake_post)
        monkeypatch.setattr("vopa.v14.ingestion.dotsocr_parser.time.sleep", lambda *_: None)
        parser = DotsOCRParser(
            backend="http",
            api_url="http://localhost:18000/parse",
            max_retries=1,
            retry_backoff_seconds=0.01,
        )

        with pytest.raises(RuntimeError, match="request failed"):
            parser.parse(str(test_file))
