"""Tests for Vector Search in CKB."""

import math
import pytest
from vopa.v14.ckb.vector_search import cosine_similarity
from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.ckb import Entity, Chunk, EntitySource
from vopa.v14.models.enums import EntityType


class TestCosineSimilarity:
    def test_identical_vectors(self):
        assert cosine_similarity([1.0, 0.0], [1.0, 0.0]) == pytest.approx(1.0)

    def test_orthogonal_vectors(self):
        assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)

    def test_opposite_vectors(self):
        assert cosine_similarity([1.0, 0.0], [-1.0, 0.0]) == pytest.approx(-1.0)

    def test_similar_vectors(self):
        sim = cosine_similarity([1.0, 1.0], [1.0, 0.9])
        assert sim > 0.99

    def test_zero_vector(self):
        assert cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0

    def test_dimension_mismatch(self):
        with pytest.raises(ValueError, match="dimension mismatch"):
            cosine_similarity([1.0], [1.0, 2.0])

    def test_high_dimensional(self):
        a = [1.0] * 3072
        b = [1.0] * 3072
        assert cosine_similarity(a, b) == pytest.approx(1.0)


@pytest.fixture
def ckb_with_embeddings():
    ckb = CompanyKnowledgeBase()
    doc = ckb.register_document(filename="test.pdf", title="Test", content_hash="h1")

    e1 = Entity(
        canonical_name="Sicurezza",
        entity_type=EntityType.CONCEPT,
        definition="Protezione da rischi",
        embedding=[1.0, 0.0, 0.0],
        sources=[EntitySource(document_id=doc.id)],
    )
    e2 = Entity(
        canonical_name="Qualità",
        entity_type=EntityType.CONCEPT,
        definition="Conformità ai requisiti",
        embedding=[0.0, 1.0, 0.0],
        sources=[EntitySource(document_id=doc.id)],
    )
    e3 = Entity(
        canonical_name="Rischio",
        entity_type=EntityType.CONCEPT,
        definition="Probabilità di danno",
        embedding=[0.9, 0.1, 0.0],  # Similar to Sicurezza
        sources=[EntitySource(document_id=doc.id)],
    )
    e_no_emb = Entity(
        canonical_name="NoEmbed",
        entity_type=EntityType.CONCEPT,
        sources=[EntitySource(document_id=doc.id)],
    )
    ckb.add_entity(e1)
    ckb.add_entity(e2)
    ckb.add_entity(e3)
    ckb.add_entity(e_no_emb)

    c1 = Chunk(
        document_id=doc.id,
        content="Content about sicurezza",
        entity_ids=[e1.id],
        embedding=[1.0, 0.0, 0.0],
    )
    c2 = Chunk(
        document_id=doc.id,
        content="Content about qualità",
        entity_ids=[e2.id],
        embedding=[0.0, 1.0, 0.0],
    )
    ckb.add_chunk(c1)
    ckb.add_chunk(c2)

    return ckb, (e1, e2, e3, e_no_emb), (c1, c2)


class TestSearchEntitiesByEmbedding:
    def test_finds_similar_entity(self, ckb_with_embeddings):
        ckb, (e1, e2, e3, _), _ = ckb_with_embeddings
        results = ckb.search_entities_by_embedding([1.0, 0.0, 0.0], top_k=5, threshold=0.5)
        # Should find Sicurezza (exact) and Rischio (similar)
        entity_ids = [e.id for e, _ in results]
        assert e1.id in entity_ids
        assert e3.id in entity_ids

    def test_respects_threshold(self, ckb_with_embeddings):
        ckb, (e1, e2, e3, _), _ = ckb_with_embeddings
        results = ckb.search_entities_by_embedding([1.0, 0.0, 0.0], top_k=10, threshold=0.99)
        # Only exact match should pass
        entity_ids = [e.id for e, _ in results]
        assert e1.id in entity_ids
        assert e2.id not in entity_ids

    def test_respects_top_k(self, ckb_with_embeddings):
        ckb, _, _ = ckb_with_embeddings
        results = ckb.search_entities_by_embedding([1.0, 0.0, 0.0], top_k=1, threshold=0.0)
        assert len(results) == 1

    def test_skips_entities_without_embedding(self, ckb_with_embeddings):
        ckb, (_, _, _, e_no_emb), _ = ckb_with_embeddings
        results = ckb.search_entities_by_embedding([1.0, 0.0, 0.0], top_k=10, threshold=0.0)
        entity_ids = [e.id for e, _ in results]
        assert e_no_emb.id not in entity_ids

    def test_sorted_by_similarity(self, ckb_with_embeddings):
        ckb, _, _ = ckb_with_embeddings
        results = ckb.search_entities_by_embedding([1.0, 0.0, 0.0], top_k=10, threshold=0.0)
        scores = [s for _, s in results]
        assert scores == sorted(scores, reverse=True)

    def test_empty_ckb(self):
        ckb = CompanyKnowledgeBase()
        results = ckb.search_entities_by_embedding([1.0, 0.0], top_k=5, threshold=0.0)
        assert results == []


class TestSearchChunksByEmbedding:
    def test_finds_similar_chunk(self, ckb_with_embeddings):
        ckb, _, (c1, c2) = ckb_with_embeddings
        results = ckb.search_chunks_by_embedding([1.0, 0.0, 0.0], top_k=5, threshold=0.5)
        chunk_ids = [c.id for c, _ in results]
        assert c1.id in chunk_ids

    def test_respects_threshold(self, ckb_with_embeddings):
        ckb, _, (c1, c2) = ckb_with_embeddings
        results = ckb.search_chunks_by_embedding([1.0, 0.0, 0.0], top_k=10, threshold=0.99)
        chunk_ids = [c.id for c, _ in results]
        assert c1.id in chunk_ids
        assert c2.id not in chunk_ids


class TestSearchByText:
    def test_search_entities_by_text(self, ckb_with_embeddings):
        ckb, (e1, _, _, _), _ = ckb_with_embeddings

        class MockEmbedder:
            def embed(self, text: str) -> list[float]:
                return [1.0, 0.0, 0.0]

        results = ckb.search_entities_by_text("sicurezza", MockEmbedder(), top_k=5, threshold=0.5)
        entity_ids = [e.id for e, _ in results]
        assert e1.id in entity_ids

    def test_search_chunks_by_text(self, ckb_with_embeddings):
        ckb, _, (c1, _) = ckb_with_embeddings

        class MockEmbedder:
            def embed(self, text: str) -> list[float]:
                return [1.0, 0.0, 0.0]

        results = ckb.search_chunks_by_text("sicurezza", MockEmbedder(), top_k=5, threshold=0.5)
        chunk_ids = [c.id for c, _ in results]
        assert c1.id in chunk_ids
