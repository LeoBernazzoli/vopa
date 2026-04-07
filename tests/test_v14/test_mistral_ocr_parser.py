"""Tests for MistralOCRParser."""

from types import SimpleNamespace

import httpx
import pytest

from vopa.v14.ingestion.mistral_ocr_parser import MistralOCRParser


MOCK_RESPONSE = {
    "pages": [
        {
            "index": 0,
            "markdown": "# Titolo\n\nParagrafo iniziale.\n\n## Sezione\n\nContenuto sezione.",
        },
        {
            "index": 1,
            "markdown": "Testo pagina due senza heading.",
        },
    ],
    "usage_info": {"pages_processed": 2, "doc_size_bytes": 1234},
}


class TestMistralOCRParser:
    def test_parse_success(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        def fake_post(url, json, headers, timeout):
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: MOCK_RESPONSE,
            )

        monkeypatch.setattr("vopa.v14.ingestion.mistral_ocr_parser.httpx.post", fake_post)
        parser = MistralOCRParser(api_key="test-key")
        result = parser.parse(str(test_file))

        assert result["page_count"] == 2
        assert len(result["sections"]) >= 2
        assert "Paragrafo iniziale." in result["raw_text"]
        assert result["usage_info"]["pages_processed"] == 2

    def test_parse_with_page_range_sets_pages_payload(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        captured = {}

        def fake_post(url, json, headers, timeout):
            captured["payload"] = json
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: MOCK_RESPONSE,
            )

        monkeypatch.setattr("vopa.v14.ingestion.mistral_ocr_parser.httpx.post", fake_post)
        parser = MistralOCRParser(api_key="test-key")
        parser.parse(str(test_file), page_range=(2, 3))
        assert captured["payload"]["pages"] == [1, 2]

    def test_missing_api_key_raises(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")
        monkeypatch.delenv("MISTRAL_API_KEY", raising=False)
        parser = MistralOCRParser(api_key=None)
        with pytest.raises(RuntimeError, match="MISTRAL_API_KEY"):
            parser.parse(str(test_file))

    def test_invalid_response_shape_raises(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        def fake_post(url, json, headers, timeout):
            return SimpleNamespace(
                status_code=200,
                raise_for_status=lambda: None,
                json=lambda: {"unexpected": True},
            )

        monkeypatch.setattr("vopa.v14.ingestion.mistral_ocr_parser.httpx.post", fake_post)
        parser = MistralOCRParser(api_key="test-key")
        with pytest.raises(ValueError, match="missing 'pages'"):
            parser.parse(str(test_file))

    def test_retries_on_503_then_success(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")
        attempts = {"count": 0}

        class FakeResponse:
            def __init__(self, status_code, payload=None):
                self.status_code = status_code
                self._payload = payload or {}
                self.text = "error"

            def raise_for_status(self):
                if self.status_code >= 400:
                    req = httpx.Request("POST", "https://api.mistral.ai/v1/ocr")
                    resp = httpx.Response(self.status_code, request=req, text=self.text)
                    raise httpx.HTTPStatusError("upstream", request=req, response=resp)

            def json(self):
                return self._payload

        def fake_post(url, json, headers, timeout):
            attempts["count"] += 1
            if attempts["count"] == 1:
                return FakeResponse(503)
            return FakeResponse(200, MOCK_RESPONSE)

        monkeypatch.setattr("vopa.v14.ingestion.mistral_ocr_parser.httpx.post", fake_post)
        monkeypatch.setattr("vopa.v14.ingestion.mistral_ocr_parser.time.sleep", lambda *_: None)
        parser = MistralOCRParser(api_key="test-key", max_retries=2, retry_backoff_seconds=0.01)
        result = parser.parse(str(test_file))
        assert result["page_count"] == 2
        assert attempts["count"] == 2

    def test_auth_error_message(self, tmp_path, monkeypatch):
        test_file = tmp_path / "sample.pdf"
        test_file.write_bytes(b"pdf-bytes")

        class FakeResponse:
            status_code = 401
            text = "unauthorized"

            def raise_for_status(self):
                req = httpx.Request("POST", "https://api.mistral.ai/v1/ocr")
                resp = httpx.Response(401, request=req, text=self.text)
                raise httpx.HTTPStatusError("unauthorized", request=req, response=resp)

            def json(self):
                return {}

        def fake_post(url, json, headers, timeout):
            return FakeResponse()

        monkeypatch.setattr("vopa.v14.ingestion.mistral_ocr_parser.httpx.post", fake_post)
        parser = MistralOCRParser(api_key="bad-key")
        with pytest.raises(RuntimeError, match="auth failed"):
            parser.parse(str(test_file))
