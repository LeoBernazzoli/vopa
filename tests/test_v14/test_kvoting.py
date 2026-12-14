"""Tests for KVotingEntityExtractor."""

from unittest.mock import MagicMock

import pytest

from vopa.v14.ingestion.kvoting_extractor import KVotingEntityExtractor

# Sample entity results for mock extractors
RUN_1 = [
    {
        "canonical_name": "ISO 9001",
        "entity_type": "concept",
        "definition": "Standard qualita",
        "aliases": [],
        "confidence": 0.9,
    },
    {
        "canonical_name": "Audit Interno",
        "entity_type": "procedure",
        "definition": "Processo di verifica",
        "aliases": ["audit"],
        "confidence": 0.8,
    },
    {
        "canonical_name": "Hallucination Entity",
        "entity_type": "concept",
        "definition": "Non esiste",
        "aliases": [],
        "confidence": 0.4,
    },
]

RUN_2 = [
    {
        "canonical_name": "ISO 9001",
        "entity_type": "concept",
        "definition": "Standard internazionale per la gestione qualita",
        "aliases": ["9001"],
        "confidence": 0.85,
    },
    {
        "canonical_name": "Audit Interno",
        "entity_type": "procedure",
        "definition": "Verifica interna",
        "aliases": ["internal audit"],
        "confidence": 0.75,
    },
    {
        "canonical_name": "Non Conformita",
        "entity_type": "concept",
        "definition": "Mancato requisito",
        "aliases": [],
        "confidence": 0.7,
    },
]

RUN_3 = [
    {
        "canonical_name": "ISO 9001",
        "entity_type": "concept",
        "definition": "Standard ISO per qualita",
        "aliases": ["ISO"],
        "confidence": 0.95,
    },
    {
        "canonical_name": "Audit Interno",
        "entity_type": "procedure",
        "definition": "Audit condotto internamente per valutare conformita ai requisiti",
        "aliases": [],
        "confidence": 0.85,
    },
    {
        "canonical_name": "Non Conformita",
        "entity_type": "concept",
        "definition": "Deviazione dai requisiti specificati",
        "aliases": ["NC"],
        "confidence": 0.65,
    },
]


@pytest.fixture
def mock_extractor():
    """Mock extractor that returns different results each call."""
    extractor = MagicMock()
    extractor.extract_entities.side_effect = [RUN_1, RUN_2, RUN_3]
    return extractor


class TestConsensusFiltering:
    def test_keeps_entities_with_consensus(self, mock_extractor):
        kvoting = KVotingEntityExtractor(mock_extractor, k=3, consensus_threshold=0.66)
        result = kvoting.extract_entities("test text", "section", "doc-1")

        names = [e["canonical_name"] for e in result]
        # ISO 9001 appears in all 3, Audit Interno in all 3, Non Conformita in 2/3
        assert "ISO 9001" in names
        assert "Audit Interno" in names
        assert "Non Conformita" in names

    def test_filters_hallucinated_entities(self, mock_extractor):
        kvoting = KVotingEntityExtractor(mock_extractor, k=3, consensus_threshold=0.66)
        result = kvoting.extract_entities("test text", "section", "doc-1")

        names = [e["canonical_name"] for e in result]
        # "Hallucination Entity" only appears in 1/3 runs -> filtered out
        assert "Hallucination Entity" not in names

    def test_runs_k_extractions(self, mock_extractor):
        kvoting = KVotingEntityExtractor(mock_extractor, k=3)
        kvoting.extract_entities("test text", "section", "doc-1")

        assert mock_extractor.extract_entities.call_count == 3

    def test_high_threshold_filters_more(self, mock_extractor):
        # With threshold=1.0, only entities in ALL runs pass
        kvoting = KVotingEntityExtractor(mock_extractor, k=3, consensus_threshold=1.0)
        result = kvoting.extract_entities("test text", "section", "doc-1")

        names = [e["canonical_name"] for e in result]
        assert "ISO 9001" in names
        assert "Audit Interno" in names
        # Non Conformita only in 2/3 runs -> filtered out with threshold=1.0
        assert "Non Conformita" not in names


class TestMergeBehavior:
    def test_averages_confidence(self, mock_extractor):
        kvoting = KVotingEntityExtractor(mock_extractor, k=3, consensus_threshold=0.66)
        result = kvoting.extract_entities("test text", "section", "doc-1")

        iso = next(e for e in result if e["canonical_name"] == "ISO 9001")
        # Confidences: 0.9, 0.85, 0.95 -> avg = 0.9
        assert abs(iso["confidence"] - 0.9) < 0.01

    def test_keeps_longest_definition(self, mock_extractor):
        kvoting = KVotingEntityExtractor(mock_extractor, k=3, consensus_threshold=0.66)
        result = kvoting.extract_entities("test text", "section", "doc-1")

        audit = next(e for e in result if e["canonical_name"] == "Audit Interno")
        # Run 3 has the longest definition
        assert "conformita ai requisiti" in audit["definition"]

    def test_unions_aliases(self, mock_extractor):
        kvoting = KVotingEntityExtractor(mock_extractor, k=3, consensus_threshold=0.66)
        result = kvoting.extract_entities("test text", "section", "doc-1")

        iso = next(e for e in result if e["canonical_name"] == "ISO 9001")
        # Should have aliases from all runs: "9001", "ISO"
        assert "9001" in iso["aliases"]
        assert "ISO" in iso["aliases"]

    def test_unions_audit_aliases(self, mock_extractor):
        kvoting = KVotingEntityExtractor(mock_extractor, k=3, consensus_threshold=0.66)
        result = kvoting.extract_entities("test text", "section", "doc-1")

        audit = next(e for e in result if e["canonical_name"] == "Audit Interno")
        assert "audit" in audit["aliases"]
        assert "internal audit" in audit["aliases"]


class TestEdgeCases:
    def test_empty_text(self):
        extractor = MagicMock()
        kvoting = KVotingEntityExtractor(extractor, k=3)
        result = kvoting.extract_entities("", "section", "doc-1")
        assert result == []
        extractor.extract_entities.assert_not_called()

    def test_k_equals_1(self):
        """With K=1, behaves like single extraction."""
        extractor = MagicMock()
        extractor.extract_entities.return_value = [
            {"canonical_name": "Test", "entity_type": "concept", "confidence": 0.8}
        ]
        kvoting = KVotingEntityExtractor(extractor, k=1, consensus_threshold=0.5)
        result = kvoting.extract_entities("text", "section", "doc-1")

        assert len(result) == 1
        assert result[0]["canonical_name"] == "Test"

    def test_all_runs_fail(self):
        """When all extraction rounds fail, return empty list."""
        extractor = MagicMock()
        extractor.extract_entities.side_effect = Exception("API Error")
        kvoting = KVotingEntityExtractor(extractor, k=3)
        result = kvoting.extract_entities("text", "section", "doc-1")
        assert result == []

    def test_partial_failures(self):
        """When some runs fail, use results from successful ones."""
        extractor = MagicMock()
        extractor.extract_entities.side_effect = [
            [{"canonical_name": "A", "entity_type": "concept", "confidence": 0.8}],
            Exception("API Error"),
            [{"canonical_name": "A", "entity_type": "concept", "confidence": 0.9}],
        ]
        kvoting = KVotingEntityExtractor(extractor, k=3, consensus_threshold=0.66)
        result = kvoting.extract_entities("text", "section", "doc-1")

        # A appears in 2/2 successful runs, threshold is 0.66 * 2 = 1.32 -> min_appearances = 1
        assert len(result) == 1
        assert result[0]["canonical_name"] == "A"

    def test_implements_protocol(self):
        """KVotingEntityExtractor can be used as an EntityExtractorProtocol."""
        extractor = MagicMock()
        extractor.extract_entities.return_value = []
        kvoting = KVotingEntityExtractor(extractor, k=1)
        # Should have the extract_entities method with correct signature
        assert callable(kvoting.extract_entities)
        result = kvoting.extract_entities("text", "section", "doc-1")
        assert isinstance(result, list)


class TestFuzzyMatching:
    def test_exact_name_match(self):
        """Entities with identical names are merged."""
        extractor = MagicMock()
        extractor.extract_entities.side_effect = [
            [{"canonical_name": "ISO 9001", "entity_type": "concept", "confidence": 0.8}],
            [{"canonical_name": "ISO 9001", "entity_type": "concept", "confidence": 0.9}],
        ]
        kvoting = KVotingEntityExtractor(extractor, k=2, consensus_threshold=0.5)
        result = kvoting.extract_entities("text", "section", "doc-1")
        assert len(result) == 1

    def test_case_insensitive_match(self):
        """Entities with different cases are merged."""
        extractor = MagicMock()
        extractor.extract_entities.side_effect = [
            [{"canonical_name": "ISO 9001", "entity_type": "concept", "confidence": 0.8}],
            [{"canonical_name": "iso 9001", "entity_type": "concept", "confidence": 0.9}],
        ]
        kvoting = KVotingEntityExtractor(extractor, k=2, consensus_threshold=0.5)
        result = kvoting.extract_entities("text", "section", "doc-1")
        assert len(result) == 1

    def test_word_overlap_match(self):
        """Entities with high word overlap are merged."""
        extractor = MagicMock()
        extractor.extract_entities.side_effect = [
            [{"canonical_name": "gestione qualita", "entity_type": "concept", "confidence": 0.8}],
            [{"canonical_name": "gestione qualita", "entity_type": "concept", "confidence": 0.9}],
        ]
        kvoting = KVotingEntityExtractor(extractor, k=2, consensus_threshold=0.5)
        result = kvoting.extract_entities("text", "section", "doc-1")
        assert len(result) == 1

    def test_different_names_not_merged(self):
        """Entities with different names stay separate."""
        extractor = MagicMock()
        extractor.extract_entities.side_effect = [
            [
                {"canonical_name": "ISO 9001", "entity_type": "concept", "confidence": 0.8},
                {"canonical_name": "Audit", "entity_type": "procedure", "confidence": 0.7},
            ],
            [
                {"canonical_name": "ISO 9001", "entity_type": "concept", "confidence": 0.9},
                {"canonical_name": "Audit", "entity_type": "procedure", "confidence": 0.8},
            ],
        ]
        kvoting = KVotingEntityExtractor(extractor, k=2, consensus_threshold=0.5)
        result = kvoting.extract_entities("text", "section", "doc-1")
        assert len(result) == 2
