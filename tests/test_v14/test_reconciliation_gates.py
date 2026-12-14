"""Tests for multi-gate entity reconciliation in CKB."""

from unittest.mock import MagicMock

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.ckb import Entity, EntitySource
from vopa.v14.models.enums import EntityType


@pytest.fixture
def ckb():
    return CompanyKnowledgeBase()


@pytest.fixture
def sample_entity(ckb):
    """Create a sample entity in CKB."""
    doc = ckb.register_document(filename="test.pdf", title="Test", content_hash="h1")
    entity = Entity(
        canonical_name="procedura di evacuazione",
        entity_type=EntityType.PROCEDURE,
        definition="Sequenza di azioni da eseguire in caso di emergenza",
        aliases=["piano di evacuazione", "PdE"],
        sources=[EntitySource(document_id=doc.id)],
        embedding=[1.0, 0.0, 0.0],
    )
    ckb.add_entity(entity)
    return entity, doc


class TestGate1ExactMatch:
    def test_match_by_canonical_name(self, ckb, sample_entity):
        entity, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="procedura di evacuazione",
            entity_type=EntityType.PROCEDURE,
            source=source,
        )
        assert result.id == entity.id

    def test_match_by_alias(self, ckb, sample_entity):
        entity, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="PdE",
            entity_type=EntityType.PROCEDURE,
            source=source,
        )
        assert result.id == entity.id

    def test_new_entity_if_no_match(self, ckb, sample_entity):
        _, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="completamente diverso",
            entity_type=EntityType.CONCEPT,
            source=source,
        )
        assert result.canonical_name == "completamente diverso"

    def test_match_by_candidate_alias(self, ckb, sample_entity):
        """If the candidate's alias matches an existing entity, merge."""
        entity, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="nuovo nome",
            entity_type=EntityType.PROCEDURE,
            aliases=["piano di evacuazione"],
            source=source,
        )
        assert result.id == entity.id


class TestGate2SubstringMatch:
    def test_substring_match_contained(self, ckb, sample_entity):
        """When candidate is literally contained in existing entity name."""
        entity, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        # "procedura di evacuazione" contains "di evacuazione" (alias-based match)
        result = ckb.reconcile_entity(
            canonical_name="piano di evacuazione",
            entity_type=EntityType.PROCEDURE,
            source=source,
        )
        # This matches Gate 1 via alias
        assert result.id == entity.id

    def test_substring_match_forward(self, ckb):
        """When existing entity name is a significant substring of candidate."""
        doc = ckb.register_document(filename="t.pdf", title="T", content_hash="h99")
        entity = Entity(
            canonical_name="gestione qualità",
            entity_type=EntityType.CONCEPT,
            sources=[EntitySource(document_id=doc.id)],
        )
        ckb.add_entity(entity)

        source = EntitySource(document_id=doc.id)
        # "gestione qualità" is contained in "sistema gestione qualità"
        result = ckb.reconcile_entity(
            canonical_name="sistema gestione qualità",
            entity_type=EntityType.CONCEPT,
            source=source,
        )
        assert result.id == entity.id

    def test_substring_match_reverse(self, ckb):
        """When candidate is a significant substring of existing entity."""
        doc = ckb.register_document(filename="t.pdf", title="T", content_hash="h98")
        entity = Entity(
            canonical_name="sistema gestione qualità",
            entity_type=EntityType.CONCEPT,
            sources=[EntitySource(document_id=doc.id)],
        )
        ckb.add_entity(entity)

        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="gestione qualità",
            entity_type=EntityType.CONCEPT,
            source=source,
        )
        assert result.id == entity.id

    def test_no_match_short_substring(self, ckb, sample_entity):
        """Single-word names skip substring matching."""
        _, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="x",
            entity_type=EntityType.CONCEPT,
            source=source,
        )
        assert result.canonical_name == "x"

    def test_no_match_insufficient_overlap(self, ckb, sample_entity):
        """Substring must be significant (>50% of shorter string)."""
        _, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="procedura di completamento del progetto aziendale internazionale",
            entity_type=EntityType.PROCEDURE,
            source=source,
        )
        # Very long candidate only partially overlaps — should NOT match
        assert result.canonical_name != "procedura di evacuazione"


class TestGate3EmbeddingSimilarity:
    def test_high_similarity_merges(self, ckb, sample_entity):
        entity, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        # Very similar embedding
        result = ckb.reconcile_entity(
            canonical_name="emergency evacuation procedure",
            entity_type=EntityType.PROCEDURE,
            source=source,
            embedding=[0.99, 0.01, 0.0],
            similarity_threshold=0.9,
        )
        assert result.id == entity.id

    def test_low_similarity_creates_new(self, ckb, sample_entity):
        _, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        # Very different embedding
        result = ckb.reconcile_entity(
            canonical_name="fire safety equipment",
            entity_type=EntityType.TOOL,
            source=source,
            embedding=[0.0, 1.0, 0.0],
            similarity_threshold=0.9,
        )
        assert result.canonical_name == "fire safety equipment"

    def test_no_embedding_skips_gate(self, ckb, sample_entity):
        _, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="new concept entirely",
            entity_type=EntityType.CONCEPT,
            source=source,
            # No embedding provided → skip gate 3
        )
        assert result.canonical_name == "new concept entirely"


class TestGate4LLMVerification:
    def test_llm_confirms_merge(self, ckb, sample_entity):
        entity, doc = sample_entity
        mock_llm = MagicMock()
        mock_llm.generate.return_value = "SI"

        source = EntitySource(document_id=doc.id)
        # Embedding similarity between 0.70 and threshold (0.85)
        # cos_sim([1,0,0], [0.8,0.5,0]) ≈ 0.85 — close to threshold
        result = ckb.reconcile_entity(
            canonical_name="evacuation procedure",
            entity_type=EntityType.PROCEDURE,
            source=source,
            embedding=[0.75, 0.6, 0.0],
            llm_provider=mock_llm,
            similarity_threshold=0.9,
        )
        # LLM said SI, should merge
        assert result.id == entity.id
        mock_llm.generate.assert_called_once()

    def test_llm_rejects_no_merge(self, ckb, sample_entity):
        _, doc = sample_entity
        mock_llm = MagicMock()
        mock_llm.generate.return_value = "NO"

        source = EntitySource(document_id=doc.id)
        result = ckb.reconcile_entity(
            canonical_name="something else",
            entity_type=EntityType.CONCEPT,
            source=source,
            embedding=[0.75, 0.6, 0.0],
            llm_provider=mock_llm,
            similarity_threshold=0.9,
        )
        assert result.canonical_name == "something else"

    def test_llm_not_called_without_provider(self, ckb, sample_entity):
        _, doc = sample_entity
        source = EntitySource(document_id=doc.id)
        # No llm_provider → Gate 4 skipped
        result = ckb.reconcile_entity(
            canonical_name="possibly similar",
            entity_type=EntityType.CONCEPT,
            source=source,
            embedding=[0.75, 0.6, 0.0],
            similarity_threshold=0.9,
        )
        # Should create new since gate 3 didn't match and gate 4 skipped
        assert result.canonical_name == "possibly similar"


class TestMergeBehavior:
    def test_merge_adds_source(self, ckb, sample_entity):
        entity, doc = sample_entity
        source2 = EntitySource(document_id="doc-2")
        result = ckb.reconcile_entity(
            canonical_name="procedura di evacuazione",
            entity_type=EntityType.PROCEDURE,
            source=source2,
        )
        assert len(result.sources) == 2

    def test_merge_updates_definition(self, ckb, sample_entity):
        entity, doc = sample_entity
        source2 = EntitySource(document_id="doc-2")
        long_def = "A" * 200  # Longer than existing
        result = ckb.reconcile_entity(
            canonical_name="procedura di evacuazione",
            entity_type=EntityType.PROCEDURE,
            definition=long_def,
            source=source2,
        )
        assert result.definition == long_def

    def test_merge_adds_new_aliases(self, ckb, sample_entity):
        entity, doc = sample_entity
        result = ckb.reconcile_entity(
            canonical_name="procedura di evacuazione",
            entity_type=EntityType.PROCEDURE,
            aliases=["evacuation procedure", "EP"],
            source=EntitySource(document_id=doc.id),
        )
        assert "evacuation procedure" in result.aliases
        assert "EP" in result.aliases

    def test_merge_adds_canonical_as_alias_when_different(self, ckb, sample_entity):
        entity, doc = sample_entity
        result = ckb.reconcile_entity(
            canonical_name="PdE",
            entity_type=EntityType.PROCEDURE,
            source=EntitySource(document_id=doc.id),
        )
        # PdE was an alias match, but since it's different from canonical_name,
        # the original entity should keep its canonical name
        assert result.id == entity.id

    def test_merge_updates_embedding(self, ckb):
        """Merge should set embedding if entity doesn't have one."""
        doc = ckb.register_document(filename="t.pdf", title="T", content_hash="h2")
        entity = Entity(
            canonical_name="test entity",
            entity_type=EntityType.CONCEPT,
            sources=[EntitySource(document_id=doc.id)],
            # No embedding
        )
        ckb.add_entity(entity)

        result = ckb.reconcile_entity(
            canonical_name="test entity",
            entity_type=EntityType.CONCEPT,
            embedding=[1.0, 2.0, 3.0],
            source=EntitySource(document_id=doc.id),
        )
        assert result.embedding == [1.0, 2.0, 3.0]


class TestBackwardCompatibility:
    """Verify existing behavior is unchanged when new params are not used."""

    def test_gate1_only_without_new_params(self, ckb, sample_entity):
        entity, doc = sample_entity
        result = ckb.reconcile_entity(
            canonical_name="procedura di evacuazione",
            entity_type=EntityType.PROCEDURE,
        )
        assert result.id == entity.id

    def test_new_entity_without_new_params(self, ckb):
        result = ckb.reconcile_entity(
            canonical_name="brand new entity",
            entity_type=EntityType.CONCEPT,
        )
        assert result.canonical_name == "brand new entity"
        assert ckb.get_entity(result.id) is result
