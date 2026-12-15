"""Tests for ClaudeEntityExtractor with mock Anthropic client."""

import json
from unittest.mock import MagicMock

import pytest

from vopa.v14.ingestion.claude_entity_extractor import ClaudeEntityExtractor
from vopa.v14.models.ckb import EntityTypeDefinition


class MockTextBlock:
    def __init__(self, text: str):
        self.text = text


class MockResponse:
    def __init__(self, text: str):
        self.content = [MockTextBlock(text)]


SAMPLE_ENTITIES_JSON = json.dumps(
    [
        {
            "canonical_name": "procedura di evacuazione",
            "entity_type": "procedure",
            "definition": "Sequenza di azioni da eseguire in caso di emergenza",
            "aliases": ["piano di evacuazione", "PdE"],
            "confidence": 0.92,
        },
        {
            "canonical_name": "RSPP",
            "entity_type": "role",
            "definition": "Responsabile del Servizio di Prevenzione e Protezione",
            "aliases": ["responsabile sicurezza"],
            "confidence": 0.88,
        },
    ]
)


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.messages.create.return_value = MockResponse(SAMPLE_ENTITIES_JSON)
    return client


@pytest.fixture
def extractor(mock_client):
    return ClaudeEntityExtractor(client=mock_client)


class TestExtractEntities:
    def test_returns_list(self, extractor):
        result = extractor.extract_entities("Testo di test", "Sezione", "doc-1")
        assert isinstance(result, list)

    def test_extracts_entities(self, extractor):
        result = extractor.extract_entities("Testo di test", "Sezione", "doc-1")
        assert len(result) == 2

    def test_entity_has_required_keys(self, extractor):
        result = extractor.extract_entities("Testo", "Sezione", "doc-1")
        for entity in result:
            assert "canonical_name" in entity
            assert "entity_type" in entity
            assert "definition" in entity
            assert "aliases" in entity
            assert "confidence" in entity

    def test_entity_values(self, extractor):
        result = extractor.extract_entities("Testo", "Sezione", "doc-1")
        names = [e["canonical_name"] for e in result]
        assert "procedura di evacuazione" in names
        assert "RSPP" in names

    def test_entity_type_validated(self, mock_client):
        bad_json = json.dumps(
            [
                {
                    "canonical_name": "test",
                    "entity_type": "invalid_type",
                    "definition": "",
                    "aliases": [],
                    "confidence": 0.5,
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(bad_json)
        extractor = ClaudeEntityExtractor(client=mock_client)
        result = extractor.extract_entities("text", "section", "doc-1")
        assert result[0]["entity_type"] == "concept"  # Falls back to concept

    def test_confidence_clamped(self, mock_client):
        bad_json = json.dumps(
            [
                {
                    "canonical_name": "test",
                    "entity_type": "concept",
                    "confidence": 1.5,
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(bad_json)
        extractor = ClaudeEntityExtractor(client=mock_client)
        result = extractor.extract_entities("text", "section", "doc-1")
        assert result[0]["confidence"] <= 1.0

    def test_empty_text_returns_empty(self, extractor):
        result = extractor.extract_entities("", "Sezione", "doc-1")
        assert result == []

    def test_handles_code_block_response(self, mock_client):
        code_block = f"```json\n{SAMPLE_ENTITIES_JSON}\n```"
        mock_client.messages.create.return_value = MockResponse(code_block)
        extractor = ClaudeEntityExtractor(client=mock_client)
        result = extractor.extract_entities("text", "section", "doc-1")
        assert len(result) == 2


class TestFallback:
    def test_fallback_on_error(self, mock_client):
        mock_client.messages.create.side_effect = Exception("API error")
        mock_fallback = MagicMock()
        mock_fallback.extract_entities.return_value = [
            {
                "canonical_name": "fallback",
                "entity_type": "concept",
                "definition": "",
                "aliases": [],
                "confidence": 0.5,
            }
        ]
        extractor = ClaudeEntityExtractor(client=mock_client, fallback_extractor=mock_fallback)
        result = extractor.extract_entities("text", "section", "doc-1")
        assert len(result) == 1
        assert result[0]["canonical_name"] == "fallback"

    def test_returns_empty_on_error_without_fallback(self, mock_client):
        mock_client.messages.create.side_effect = Exception("API error")
        extractor = ClaudeEntityExtractor(client=mock_client)
        result = extractor.extract_entities("text", "section", "doc-1")
        assert result == []

    def test_handles_invalid_json_response(self, mock_client):
        mock_client.messages.create.return_value = MockResponse("not valid json")
        extractor = ClaudeEntityExtractor(client=mock_client)
        result = extractor.extract_entities("text", "section", "doc-1")
        assert result == []


class TestCallsApi:
    def test_passes_system_prompt(self, extractor, mock_client):
        extractor.extract_entities("text", "section", "doc-1")
        call = mock_client.messages.create.call_args
        assert (
            "instructional design" in call.kwargs["system"].lower()
            or "formazione" in call.kwargs["system"].lower()
        )

    def test_truncates_long_text(self, extractor, mock_client):
        long_text = "x" * 10000
        extractor.extract_entities(long_text, "section", "doc-1")
        call = mock_client.messages.create.call_args
        user_msg = call.kwargs["messages"][0]["content"]
        # Text should be truncated to ~4000 chars
        assert len(user_msg) < 5000

    def test_uses_specified_model(self, mock_client):
        extractor = ClaudeEntityExtractor(client=mock_client, model="claude-haiku-3")
        extractor.extract_entities("text", "section", "doc-1")
        call = mock_client.messages.create.call_args
        assert call.kwargs["model"] == "claude-haiku-3"


LITERATURE_DEFINITIONS = [
    EntityTypeDefinition(
        name="movimento_letterario",
        description="Correnti, scuole, tradizioni letterarie",
        examples=["Stil novo", "letteratura cortese"],
        bloom_default="understand",
        teachability="alta",
    ),
    EntityTypeDefinition(
        name="genere_letterario",
        description="Forme e generi di produzione letteraria",
        examples=["epica", "lirica"],
        bloom_default="understand",
        teachability="alta",
    ),
    EntityTypeDefinition(
        name="figura_storica",
        description="Autori e figure chiave",
        examples=["Dante Alighieri"],
        bloom_default="remember",
        teachability="media",
    ),
]

SAMPLE_LITERATURE_ENTITIES = json.dumps(
    [
        {
            "canonical_name": "Stil novo",
            "entity_type": "movimento_letterario",
            "definition": "Corrente poetica del XIII secolo",
            "aliases": ["dolce stil nuovo"],
            "confidence": 0.90,
        },
        {
            "canonical_name": "epica",
            "entity_type": "genere_letterario",
            "definition": "Genere narrativo di gesta eroiche",
            "aliases": [],
            "confidence": 0.85,
        },
    ]
)


class TestDynamicEntityTypes:
    def test_set_entity_types(self, mock_client):
        mock_client.messages.create.return_value = MockResponse(SAMPLE_LITERATURE_ENTITIES)
        extractor = ClaudeEntityExtractor(client=mock_client)
        extractor.set_entity_types(LITERATURE_DEFINITIONS)
        result = extractor.extract_entities("text", "section", "doc-1")
        assert len(result) == 2
        assert result[0]["entity_type"] == "movimento_letterario"
        assert result[1]["entity_type"] == "genere_letterario"

    def test_dynamic_types_uses_dynamic_prompt(self, mock_client):
        mock_client.messages.create.return_value = MockResponse(SAMPLE_LITERATURE_ENTITIES)
        extractor = ClaudeEntityExtractor(client=mock_client)
        extractor.set_entity_types(LITERATURE_DEFINITIONS)
        extractor.extract_entities("text", "section", "doc-1")
        call = mock_client.messages.create.call_args
        system = call.kwargs["system"]
        assert "movimento_letterario" in system
        assert "genere_letterario" in system
        assert "figura_storica" in system

    def test_dynamic_types_includes_filtering_rules(self, mock_client):
        mock_client.messages.create.return_value = MockResponse(SAMPLE_LITERATURE_ENTITIES)
        extractor = ClaudeEntityExtractor(client=mock_client)
        extractor.set_entity_types(LITERATURE_DEFINITIONS)
        extractor.extract_entities("text", "section", "doc-1")
        call = mock_client.messages.create.call_args
        system = call.kwargs["system"]
        assert "NON estrarre date" in system
        assert "insegnabile" in system.lower()
        assert "8-12 entità" in system

    def test_invalid_dynamic_type_falls_back_to_first(self, mock_client):
        bad_json = json.dumps(
            [
                {
                    "canonical_name": "test",
                    "entity_type": "nonexistent_type",
                    "confidence": 0.5,
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(bad_json)
        extractor = ClaudeEntityExtractor(client=mock_client)
        extractor.set_entity_types(LITERATURE_DEFINITIONS)
        result = extractor.extract_entities("text", "section", "doc-1")
        assert result[0]["entity_type"] == "movimento_letterario"  # First dynamic type

    def test_without_dynamic_types_uses_default_prompt(self, extractor, mock_client):
        extractor.extract_entities("text", "section", "doc-1")
        call = mock_client.messages.create.call_args
        system = call.kwargs["system"]
        # Should use original hardcoded prompt
        assert "concept:" in system or "concept" in system
        assert "procedure" in system

    def test_format_entity_types(self):
        result = ClaudeEntityExtractor._format_entity_types(LITERATURE_DEFINITIONS)
        assert "movimento_letterario" in result
        assert "Correnti, scuole, tradizioni letterarie" in result
        assert "Stil novo" in result
