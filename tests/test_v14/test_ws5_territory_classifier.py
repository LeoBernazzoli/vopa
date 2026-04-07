"""Unit tests for WS5 territory classifier.

Tests:
1. Known territory classification (entities present)
2. Known territory classification (relations present)
3. Unknown territory classification (no entities/relations)
4. Confidence scoring based on density
5. Should process for serving (Phase 1 policy)
6. Custom thresholds
"""

import pytest

from vopa.v14.ontology.territory_classifier import (
    TerritoryClassifier,
    TerritoryType,
    classify_chunk,
)


def test_classify_known_with_entities():
    """Test classification as known when entities are recognized."""
    classifier = TerritoryClassifier()

    result = classifier.classify(
        chunk_id="chunk_1",
        chunk_text="This is a test chunk with some content about HACCP and food safety.",
        recognized_entities=["entity_1", "entity_2", "entity_3"],
        recognized_relations=[],
    )

    assert result.territory == TerritoryType.KNOWN
    assert result.confidence >= 0.3
    assert result.recognized_entity_count == 3
    assert result.recognized_relation_count == 0
    assert "recognized entities" in result.reason.lower()


def test_classify_known_with_relations():
    """Test classification as known when relations are recognized."""
    classifier = TerritoryClassifier(
        min_entity_threshold=1,
        min_relation_threshold=1,
    )

    result = classifier.classify(
        chunk_id="chunk_2",
        chunk_text="This chunk discusses the relationship between procedures and policies.",
        recognized_entities=[],
        recognized_relations=["relation_1", "relation_2"],
    )

    assert result.territory == TerritoryType.KNOWN
    assert result.confidence >= 0.3
    assert result.recognized_entity_count == 0
    assert result.recognized_relation_count == 2


def test_classify_unknown_no_content():
    """Test classification as unknown when no entities or relations."""
    classifier = TerritoryClassifier()

    result = classifier.classify(
        chunk_id="chunk_3",
        chunk_text="This is completely unrelated content with no recognized elements.",
        recognized_entities=[],
        recognized_relations=[],
    )

    assert result.territory == TerritoryType.UNKNOWN
    assert result.confidence == 0.0
    assert result.recognized_entity_count == 0
    assert result.recognized_relation_count == 0
    assert "no recognized" in result.reason.lower()


def test_confidence_increases_with_density():
    """Test that confidence increases with content density."""
    classifier = TerritoryClassifier()

    # Low density (1 entity in 20 words)
    result_low = classifier.classify(
        chunk_id="chunk_4",
        chunk_text=" ".join(["word"] * 20),
        recognized_entities=["entity_1"],
        recognized_relations=[],
    )

    # High density (5 entities in 20 words)
    result_high = classifier.classify(
        chunk_id="chunk_5",
        chunk_text=" ".join(["word"] * 20),
        recognized_entities=["entity_1", "entity_2", "entity_3", "entity_4", "entity_5"],
        recognized_relations=[],
    )

    assert result_low.territory == TerritoryType.KNOWN
    assert result_high.territory == TerritoryType.KNOWN
    assert result_high.confidence > result_low.confidence


def test_confidence_capped_at_one():
    """Test that confidence is capped at 1.0."""
    classifier = TerritoryClassifier()

    # Very high density (100 entities in 10 words)
    result = classifier.classify(
        chunk_id="chunk_6",
        chunk_text=" ".join(["word"] * 10),
        recognized_entities=[f"entity_{i}" for i in range(100)],
        recognized_relations=[],
    )

    assert result.territory == TerritoryType.KNOWN
    assert result.confidence <= 1.0


def test_should_process_for_serving_known():
    """Test that known territory should be processed for serving."""
    classifier = TerritoryClassifier()

    result = classifier.classify(
        chunk_id="chunk_7",
        chunk_text="Test content",
        recognized_entities=["entity_1"],
        recognized_relations=[],
    )

    assert classifier.should_process_for_serving(result) is True


def test_should_process_for_serving_unknown():
    """Test that unknown territory should NOT be processed for serving (Phase 1 policy)."""
    classifier = TerritoryClassifier()

    result = classifier.classify(
        chunk_id="chunk_8",
        chunk_text="Test content",
        recognized_entities=[],
        recognized_relations=[],
    )

    assert classifier.should_process_for_serving(result) is False


def test_custom_entity_threshold():
    """Test classifier with custom entity threshold."""
    classifier = TerritoryClassifier(min_entity_threshold=3)

    # Below threshold
    result_below = classifier.classify(
        chunk_id="chunk_9",
        chunk_text="Test content",
        recognized_entities=["entity_1", "entity_2"],
        recognized_relations=[],
    )

    # At threshold
    result_at = classifier.classify(
        chunk_id="chunk_10",
        chunk_text="Test content",
        recognized_entities=["entity_1", "entity_2", "entity_3"],
        recognized_relations=[],
    )

    assert result_below.territory == TerritoryType.UNKNOWN
    assert result_at.territory == TerritoryType.KNOWN


def test_custom_relation_threshold():
    """Test classifier with custom relation threshold."""
    classifier = TerritoryClassifier(
        min_entity_threshold=10,  # Set high to force relation check
        min_relation_threshold=2,
    )

    # Below threshold
    result_below = classifier.classify(
        chunk_id="chunk_11",
        chunk_text="Test content",
        recognized_entities=[],
        recognized_relations=["relation_1"],
    )

    # At threshold
    result_at = classifier.classify(
        chunk_id="chunk_12",
        chunk_text="Test content",
        recognized_entities=[],
        recognized_relations=["relation_1", "relation_2"],
    )

    assert result_below.territory == TerritoryType.UNKNOWN
    assert result_at.territory == TerritoryType.KNOWN


def test_custom_confidence_threshold():
    """Test classifier with custom minimum confidence."""
    classifier = TerritoryClassifier(min_confidence_for_known=0.7)

    result = classifier.classify(
        chunk_id="chunk_13",
        chunk_text="Test content",
        recognized_entities=["entity_1"],
        recognized_relations=[],
    )

    assert result.territory == TerritoryType.KNOWN
    assert result.confidence >= 0.7


def test_classify_chunk_convenience_function():
    """Test convenience function for single chunk classification."""
    result = classify_chunk(
        chunk_id="chunk_14",
        chunk_text="Test content",
        recognized_entities=["entity_1"],
        recognized_relations=[],
    )

    assert result.territory == TerritoryType.KNOWN
    assert result.chunk_id == "chunk_14"


def test_total_tokens_counted():
    """Test that total tokens are correctly counted."""
    classifier = TerritoryClassifier()

    result = classifier.classify(
        chunk_id="chunk_15",
        chunk_text="one two three four five",
        recognized_entities=["entity_1"],
        recognized_relations=[],
    )

    assert result.total_tokens == 5
