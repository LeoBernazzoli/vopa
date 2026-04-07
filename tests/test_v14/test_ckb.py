"""Tests for V14 Company Knowledge Base service layer."""

import pytest
from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.ckb import Document, Entity, EntitySource, Relation, Chunk
from vopa.v14.models.enums import (
    DocumentFormat,
    DocumentStatus,
    EntityType,
    RelationType,
    PrerequisiteStrength,
    HierarchyType,
)
from vopa.v14.models.ckb import EntitySource


@pytest.fixture
def ckb():
    return CompanyKnowledgeBase()


@pytest.fixture
def sample_doc(ckb):
    doc = ckb.register_document(
        filename="doc.pdf",
        title="Test Doc",
        content_hash="hash123",
    )
    return doc


@pytest.fixture
def sample_entities(ckb, sample_doc):
    e1 = Entity(
        canonical_name="DPI",
        entity_type=EntityType.CONCEPT,
        definition="Dispositivi di Protezione Individuale",
        aliases=["PPE", "dispositivi di protezione"],
        sources=[EntitySource(document_id=sample_doc.id)],
    )
    e2 = Entity(
        canonical_name="Valutazione Rischi",
        entity_type=EntityType.PROCEDURE,
        definition="Processo di identificazione dei pericoli",
        aliases=["risk assessment", "VR"],
        sources=[EntitySource(document_id=sample_doc.id)],
    )
    ckb.add_entity(e1)
    ckb.add_entity(e2)
    return e1, e2


class TestDocumentManagement:
    def test_register_document(self, ckb):
        doc = ckb.register_document(
            filename="test.pdf",
            title="Test",
            content_hash="abc",
        )
        assert ckb.get_document(doc.id) is doc

    def test_get_nonexistent_document(self, ckb):
        assert ckb.get_document("nonexistent") is None

    def test_find_document_by_hash(self, ckb, sample_doc):
        found = ckb.find_document_by_hash("hash123")
        assert found is sample_doc

    def test_find_document_by_hash_not_found(self, ckb):
        assert ckb.find_document_by_hash("unknown") is None

    def test_update_document_status(self, ckb, sample_doc):
        ckb.update_document_status(sample_doc.id, DocumentStatus.PROCESSING)
        assert sample_doc.status == DocumentStatus.PROCESSING


class TestEntityManagement:
    def test_add_entity(self, ckb, sample_entities):
        e1, e2 = sample_entities
        assert ckb.get_entity(e1.id) is e1
        assert ckb.get_entity(e2.id) is e2

    def test_find_entity_by_name_exact(self, ckb, sample_entities):
        found = ckb.find_entity_by_name("DPI")
        assert found is not None
        assert found.canonical_name == "DPI"

    def test_find_entity_by_alias(self, ckb, sample_entities):
        found = ckb.find_entity_by_name("PPE")
        assert found is not None
        assert found.canonical_name == "DPI"

    def test_find_entity_by_name_not_found(self, ckb, sample_entities):
        found = ckb.find_entity_by_name("nonexistent")
        assert found is None

    def test_find_entities_by_type(self, ckb, sample_entities):
        concepts = ckb.find_entities_by_type(EntityType.CONCEPT)
        assert len(concepts) == 1
        assert concepts[0].canonical_name == "DPI"

        procedures = ckb.find_entities_by_type(EntityType.PROCEDURE)
        assert len(procedures) == 1

    def test_find_entities_for_document(self, ckb, sample_doc, sample_entities):
        entities = ckb.find_entities_for_document(sample_doc.id)
        assert len(entities) == 2

    def test_reconcile_entity_new(self, ckb, sample_doc):
        entity = ckb.reconcile_entity(
            canonical_name="New Concept",
            entity_type=EntityType.CONCEPT,
            source=EntitySource(document_id=sample_doc.id),
        )
        assert entity.canonical_name == "New Concept"
        assert ckb.get_entity(entity.id) is entity

    def test_reconcile_entity_merge(self, ckb, sample_doc, sample_entities):
        e1, _ = sample_entities
        entity = ckb.reconcile_entity(
            canonical_name="DPI",
            entity_type=EntityType.CONCEPT,
            source=EntitySource(document_id=sample_doc.id),
            definition="Updated definition",
        )
        assert entity.id == e1.id

    def test_reconcile_entity_by_alias(self, ckb, sample_doc, sample_entities):
        entity = ckb.reconcile_entity(
            canonical_name="PPE",
            entity_type=EntityType.CONCEPT,
            source=EntitySource(document_id=sample_doc.id),
        )
        assert entity.canonical_name == "DPI"


class TestRelationManagement:
    def test_add_relation(self, ckb, sample_entities):
        e1, e2 = sample_entities
        rel = Relation(
            source_entity_id=e1.id,
            target_entity_id=e2.id,
            relation_type=RelationType.PREREQUISITE,
            prerequisite_strength=PrerequisiteStrength.HARD,
        )
        ckb.add_relation(rel)
        rels = ckb.get_relations_for_entity(e1.id)
        assert len(rels) == 1
        assert rels[0].relation_type == RelationType.PREREQUISITE

    def test_get_relations_both_directions(self, ckb, sample_entities):
        e1, e2 = sample_entities
        rel = Relation(
            source_entity_id=e1.id,
            target_entity_id=e2.id,
            relation_type=RelationType.RELATED_TO,
        )
        ckb.add_relation(rel)
        rels_e2 = ckb.get_relations_for_entity(e2.id)
        assert len(rels_e2) == 1

    def test_get_prerequisites(self, ckb, sample_entities):
        e1, e2 = sample_entities
        # e1 is prerequisite for e2 (source=e1, target=e2)
        rel = Relation(
            source_entity_id=e1.id,
            target_entity_id=e2.id,
            relation_type=RelationType.PREREQUISITE,
        )
        ckb.add_relation(rel)
        # get_prerequisites_for(e2) returns entities needed before e2
        prereqs = ckb.get_prerequisites_for(e2.id)
        assert len(prereqs) == 1
        assert prereqs[0].id == e1.id

    def test_find_duplicate_relation(self, ckb, sample_entities):
        e1, e2 = sample_entities
        rel = Relation(
            source_entity_id=e1.id,
            target_entity_id=e2.id,
            relation_type=RelationType.PREREQUISITE,
        )
        ckb.add_relation(rel)
        found = ckb.find_relation(e1.id, e2.id, RelationType.PREREQUISITE)
        assert found is not None


class TestChunkManagement:
    def test_add_chunk(self, ckb, sample_doc, sample_entities):
        e1, _ = sample_entities
        chunk = Chunk(
            document_id=sample_doc.id,
            content="Test content about DPI",
            entity_ids=[e1.id],
        )
        ckb.add_chunk(chunk)
        assert ckb.get_chunk(chunk.id) is chunk

    def test_get_chunks_for_entity(self, ckb, sample_doc, sample_entities):
        e1, _ = sample_entities
        chunk = Chunk(
            document_id=sample_doc.id,
            content="Content",
            entity_ids=[e1.id],
        )
        ckb.add_chunk(chunk)
        chunks = ckb.get_chunks_for_entity(e1.id)
        assert len(chunks) == 1

    def test_get_chunks_for_document(self, ckb, sample_doc, sample_entities):
        e1, _ = sample_entities
        chunk = Chunk(
            document_id=sample_doc.id,
            content="Content",
            entity_ids=[e1.id],
        )
        ckb.add_chunk(chunk)
        chunks = ckb.get_chunks_for_document(sample_doc.id)
        assert len(chunks) == 1


class TestGlossary:
    def test_rebuild_glossary(self, ckb, sample_entities):
        ckb.rebuild_glossary()
        subset = ckb.get_glossary_subset([sample_entities[0].id])
        assert len(subset) >= 1
        assert subset[0].term == "DPI"

    def test_glossary_subset_empty(self, ckb, sample_entities):
        ckb.rebuild_glossary()
        subset = ckb.get_glossary_subset(["nonexistent"])
        assert len(subset) == 0


class TestGraphTraversal:
    def test_entity_ids_with_prerequisites(self, ckb, sample_entities):
        e1, e2 = sample_entities
        # e1 is prerequisite for e2 (source=e1, target=e2)
        ckb.add_relation(Relation(
            source_entity_id=e1.id,
            target_entity_id=e2.id,
            relation_type=RelationType.PREREQUISITE,
        ))
        # Expanding e2 should include e1 (its prerequisite)
        result = ckb.get_entity_ids_with_prerequisites([e2.id])
        assert e2.id in result
        assert e1.id in result

    def test_resolve_topic_to_entity_ids(self, ckb, sample_entities):
        ids = ckb.resolve_topic_to_entity_ids("DPI")
        assert len(ids) >= 1

    def test_resolve_topic_not_found(self, ckb, sample_entities):
        ids = ckb.resolve_topic_to_entity_ids("totally unknown topic xyz")
        assert len(ids) == 0


class TestHierarchy:
    def test_build_hierarchy(self, ckb, sample_entities):
        e1, e2 = sample_entities
        ckb.add_relation(Relation(
            source_entity_id=e1.id,
            target_entity_id=e2.id,
            relation_type=RelationType.PART_OF,
        ))
        ckb.build_hierarchy_from_relations()
        roots = ckb.get_root_nodes()
        assert isinstance(roots, list)
