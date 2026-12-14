"""Tests for ClaudeRelationExtractor with mock Anthropic client."""

import json
from unittest.mock import MagicMock

import pytest

from vopa.v14.ingestion.claude_relation_extractor import ClaudeRelationExtractor
from vopa.v14.models.ckb import Entity
from vopa.v14.models.enums import EntityType


class MockTextBlock:
    def __init__(self, text: str):
        self.text = text


class MockResponse:
    def __init__(self, text: str):
        self.content = [MockTextBlock(text)]


SAMPLE_RELATIONS_JSON = json.dumps(
    [
        {
            "source_name": "Analisi dei Pericoli",
            "target_name": "HACCP",
            "relation_type": "prerequisite",
            "confidence": 0.85,
            "evidence_text": "L'analisi dei pericoli è un prerequisito per l'HACCP",
            "prerequisite_strength": "hard",
        },
        {
            "source_name": "HACCP",
            "target_name": "Analisi dei Pericoli",
            "relation_type": "uses",
            "confidence": 0.75,
            "evidence_text": "L'HACCP utilizza l'analisi dei pericoli",
            "prerequisite_strength": None,
        },
    ]
)


@pytest.fixture
def entities():
    return [
        Entity(canonical_name="HACCP", entity_type=EntityType.CONCEPT, definition="Sistema HACCP"),
        Entity(
            canonical_name="Analisi dei Pericoli",
            entity_type=EntityType.PROCEDURE,
            definition="Identificazione rischi",
        ),
    ]


@pytest.fixture
def mock_client():
    client = MagicMock()
    client.messages.create.return_value = MockResponse(SAMPLE_RELATIONS_JSON)
    return client


@pytest.fixture
def extractor(mock_client):
    return ClaudeRelationExtractor(client=mock_client)


class TestExtractRelations:
    def test_returns_list(self, extractor, entities):
        result = extractor.extract_relations(entities, "Testo di test", "doc-1")
        assert isinstance(result, list)

    def test_extracts_relations(self, extractor, entities):
        result = extractor.extract_relations(entities, "Testo di test", "doc-1")
        assert len(result) == 2

    def test_relation_has_required_keys(self, extractor, entities):
        result = extractor.extract_relations(entities, "Testo", "doc-1")
        for rel in result:
            assert "source_name" in rel
            assert "target_name" in rel
            assert "relation_type" in rel
            assert "confidence" in rel
            assert "evidence_text" in rel
            assert "prerequisite_strength" in rel

    def test_prerequisite_has_strength(self, extractor, entities):
        result = extractor.extract_relations(entities, "Testo", "doc-1")
        prereqs = [r for r in result if r["relation_type"] == "prerequisite"]
        for p in prereqs:
            assert p["prerequisite_strength"] in ("hard", "soft")

    def test_non_prerequisite_no_strength(self, extractor, entities):
        result = extractor.extract_relations(entities, "Testo", "doc-1")
        non_prereqs = [r for r in result if r["relation_type"] != "prerequisite"]
        for r in non_prereqs:
            assert r["prerequisite_strength"] is None

    def test_empty_entities_returns_empty(self, extractor):
        result = extractor.extract_relations([], "Testo", "doc-1")
        assert result == []

    def test_empty_text_returns_empty(self, extractor, entities):
        result = extractor.extract_relations(entities, "", "doc-1")
        assert result == []

    def test_filters_invalid_entity_names(self, mock_client, entities):
        bad_json = json.dumps(
            [
                {
                    "source_name": "NonExistent",
                    "target_name": "HACCP",
                    "relation_type": "related_to",
                    "confidence": 0.5,
                    "evidence_text": "test",
                    "prerequisite_strength": None,
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(bad_json)
        extractor = ClaudeRelationExtractor(client=mock_client)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert len(result) == 0  # Filtered out

    def test_validates_relation_type(self, mock_client, entities):
        bad_json = json.dumps(
            [
                {
                    "source_name": "HACCP",
                    "target_name": "Analisi dei Pericoli",
                    "relation_type": "invalid_type",
                    "confidence": 0.5,
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(bad_json)
        extractor = ClaudeRelationExtractor(client=mock_client)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert result[0]["relation_type"] == "related_to"


class TestFallback:
    def test_fallback_on_error(self, mock_client, entities):
        mock_client.messages.create.side_effect = Exception("API error")
        mock_fallback = MagicMock()
        mock_fallback.extract_relations.return_value = [
            {
                "source_name": "A",
                "target_name": "B",
                "relation_type": "related_to",
                "confidence": 0.5,
            }
        ]
        extractor = ClaudeRelationExtractor(client=mock_client, fallback_extractor=mock_fallback)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert len(result) == 1

    def test_returns_empty_on_error_without_fallback(self, mock_client, entities):
        mock_client.messages.create.side_effect = Exception("API error")
        extractor = ClaudeRelationExtractor(client=mock_client)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert result == []

    def test_handles_invalid_json(self, mock_client, entities):
        mock_client.messages.create.return_value = MockResponse("garbage")
        extractor = ClaudeRelationExtractor(client=mock_client)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert result == []


class TestNewRelationTypes:
    """Test the new relation types: example_of, causes, contrasts_with."""

    def test_example_of_type(self, mock_client, entities):
        rel_json = json.dumps(
            [
                {
                    "source_name": "Analisi dei Pericoli",
                    "target_name": "HACCP",
                    "relation_type": "example_of",
                    "confidence": 0.80,
                    "evidence_text": "L'analisi dei pericoli è un esempio di procedura HACCP",
                    "prerequisite_strength": None,
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(rel_json)
        extractor = ClaudeRelationExtractor(client=mock_client)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert len(result) == 1
        assert result[0]["relation_type"] == "example_of"

    def test_causes_type(self, mock_client, entities):
        rel_json = json.dumps(
            [
                {
                    "source_name": "Analisi dei Pericoli",
                    "target_name": "HACCP",
                    "relation_type": "causes",
                    "confidence": 0.70,
                    "evidence_text": "L'analisi porta all'implementazione HACCP",
                    "prerequisite_strength": None,
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(rel_json)
        extractor = ClaudeRelationExtractor(client=mock_client)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert len(result) == 1
        assert result[0]["relation_type"] == "causes"

    def test_contrasts_with_type(self, mock_client, entities):
        rel_json = json.dumps(
            [
                {
                    "source_name": "HACCP",
                    "target_name": "Analisi dei Pericoli",
                    "relation_type": "contrasts_with",
                    "confidence": 0.65,
                    "evidence_text": "Approcci diversi alla sicurezza",
                    "prerequisite_strength": None,
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(rel_json)
        extractor = ClaudeRelationExtractor(client=mock_client)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert len(result) == 1
        assert result[0]["relation_type"] == "contrasts_with"

    def test_new_types_no_prerequisite_strength(self, mock_client, entities):
        """New relation types should have prerequisite_strength = None."""
        rel_json = json.dumps(
            [
                {
                    "source_name": "HACCP",
                    "target_name": "Analisi dei Pericoli",
                    "relation_type": "example_of",
                    "confidence": 0.80,
                    "evidence_text": "test",
                    "prerequisite_strength": "hard",
                }
            ]
        )
        mock_client.messages.create.return_value = MockResponse(rel_json)
        extractor = ClaudeRelationExtractor(client=mock_client)
        result = extractor.extract_relations(entities, "text", "doc-1")
        assert result[0]["prerequisite_strength"] is None

    def test_prompt_mentions_new_types(self, extractor, entities, mock_client):
        extractor.extract_relations(entities, "text", "doc-1")
        call = mock_client.messages.create.call_args
        system = call.kwargs["system"]
        assert "example_of" in system
        assert "causes" in system
        assert "contrasts_with" in system
