"""Tests for CKB model serialization (to_dict/from_dict) and CKB serialize/deserialize."""

import json
from datetime import datetime

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.ckb import (
    Chunk,
    Document,
    Entity,
    EntitySource,
    EntityTypeDefinition,
    GlossaryEntry,
    HierarchyNode,
    Relation,
)
from vopa.v14.models.enums import (
    BloomLevel,
    DocumentFormat,
    DocumentStatus,
    HierarchyType,
    PrerequisiteStrength,
    RelationType,
)

# === Model-level round-trip tests ===


class TestEntityTypeDefinitionSerialization:
    def test_roundtrip(self):
        original = EntityTypeDefinition(
            name="contesto_storico",
            description="Periodi e eventi storici",
            examples=["Medioevo", "Rinascimento"],
            bloom_default="understand",
            teachability="alta",
            base_type="concept",
        )
        data = original.to_dict()
        restored = EntityTypeDefinition.from_dict(data)
        assert restored.name == original.name
        assert restored.description == original.description
        assert restored.examples == original.examples
        assert restored.bloom_default == original.bloom_default
        assert restored.teachability == original.teachability
        assert restored.base_type == original.base_type

    def test_json_safe(self):
        etd = EntityTypeDefinition(name="test", examples=["a", "b"])
        data = etd.to_dict()
        json_str = json.dumps(data)
        assert isinstance(json_str, str)


class TestDocumentSerialization:
    def test_roundtrip(self):
        original = Document(
            id="doc-001",
            filename="textbook.pdf",
            title="Medieval Literature",
            upload_date=datetime(2026, 2, 11, 10, 30, 0),
            uploaded_by="admin",
            status=DocumentStatus.INDEXED,
            format=DocumentFormat.PDF,
            language="it",
            parsed_sections_count=15,
            extracted_entities_count=18,
            processing_duration_ms=5000,
            last_reprocessed=datetime(2026, 2, 11, 11, 0, 0),
            content_hash="abc123",
            version_of="doc-000",
        )
        data = original.to_dict()
        restored = Document.from_dict(data)
        assert restored.id == original.id
        assert restored.filename == original.filename
        assert restored.upload_date == original.upload_date
        assert restored.status == original.status
        assert restored.format == original.format
        assert restored.last_reprocessed == original.last_reprocessed
        assert restored.content_hash == original.content_hash
        assert restored.version_of == original.version_of

    def test_roundtrip_null_optional(self):
        original = Document(id="doc-002", last_reprocessed=None, version_of=None)
        data = original.to_dict()
        restored = Document.from_dict(data)
        assert restored.last_reprocessed is None
        assert restored.version_of is None


class TestEntitySourceSerialization:
    def test_roundtrip(self):
        original = EntitySource(
            document_id="doc-001",
            section="Chapter 1",
            page=5,
            extraction_date=datetime(2026, 2, 11, 10, 0, 0),
            raw_text="Il Medioevo fu un periodo...",
        )
        data = original.to_dict()
        restored = EntitySource.from_dict(data)
        assert restored.document_id == original.document_id
        assert restored.section == original.section
        assert restored.page == original.page
        assert restored.extraction_date == original.extraction_date
        assert restored.raw_text == original.raw_text


class TestEntitySerialization:
    def test_roundtrip(self):
        original = Entity(
            id="ent-001",
            canonical_name="Letteratura Medievale",
            entity_type="contesto_storico",
            definition="Studio della letteratura del Medioevo",
            definition_source="doc-001",
            aliases=["Lit. Medievale", "Medieval Literature"],
            sources=[
                EntitySource(document_id="doc-001", section="Intro", page=1),
                EntitySource(document_id="doc-002", section="Ch.3", page=12),
            ],
            created_at=datetime(2026, 2, 11, 10, 0, 0),
            last_updated=datetime(2026, 2, 11, 11, 0, 0),
            confidence=0.95,
            importance_score=0.8,
        )
        data = original.to_dict()
        restored = Entity.from_dict(data)
        assert restored.id == original.id
        assert restored.canonical_name == original.canonical_name
        assert restored.entity_type == original.entity_type
        assert restored.definition == original.definition
        assert restored.aliases == original.aliases
        assert len(restored.sources) == 2
        assert restored.sources[0].document_id == "doc-001"
        assert restored.confidence == original.confidence
        assert restored.embedding is None  # excluded

    def test_embedding_excluded(self):
        entity = Entity(id="ent-x", embedding=[0.1, 0.2, 0.3])
        data = entity.to_dict()
        assert "embedding" not in data
        restored = Entity.from_dict(data)
        assert restored.embedding is None


class TestRelationSerialization:
    def test_roundtrip(self):
        original = Relation(
            id="rel-001",
            source_entity_id="ent-001",
            target_entity_id="ent-002",
            relation_type=RelationType.PREREQUISITE,
            confidence=0.9,
            evidence_text="X requires Y",
            evidence_document_id="doc-001",
            prerequisite_strength=PrerequisiteStrength.HARD,
        )
        data = original.to_dict()
        restored = Relation.from_dict(data)
        assert restored.id == original.id
        assert restored.relation_type == RelationType.PREREQUISITE
        assert restored.prerequisite_strength == PrerequisiteStrength.HARD
        assert restored.confidence == original.confidence

    def test_roundtrip_null_prerequisite(self):
        original = Relation(id="rel-002", relation_type=RelationType.RELATED_TO)
        data = original.to_dict()
        restored = Relation.from_dict(data)
        assert restored.prerequisite_strength is None


class TestChunkSerialization:
    def test_roundtrip(self):
        original = Chunk(
            id="chk-001",
            document_id="doc-001",
            content="Il periodo medievale...",
            section_title="Introduzione",
            page=5,
            entity_ids=["ent-001", "ent-002"],
            concept_density=0.75,
            bloom_level_hint=BloomLevel.UNDERSTAND,
        )
        data = original.to_dict()
        restored = Chunk.from_dict(data)
        assert restored.id == original.id
        assert restored.content == original.content
        assert restored.entity_ids == original.entity_ids
        assert restored.bloom_level_hint == BloomLevel.UNDERSTAND
        assert restored.embedding is None  # excluded

    def test_roundtrip_null_bloom(self):
        original = Chunk(id="chk-002", bloom_level_hint=None)
        data = original.to_dict()
        restored = Chunk.from_dict(data)
        assert restored.bloom_level_hint is None


class TestGlossaryEntrySerialization:
    def test_roundtrip(self):
        original = GlossaryEntry(
            term="Medioevo",
            definition="Periodo storico dal V al XV secolo",
            entity_id="ent-001",
            related_terms=["Rinascimento", "Feudalesimo"],
            usage_example="Il Medioevo fu caratterizzato da...",
        )
        data = original.to_dict()
        restored = GlossaryEntry.from_dict(data)
        assert restored.term == original.term
        assert restored.definition == original.definition
        assert restored.related_terms == original.related_terms
        assert restored.usage_example == original.usage_example


class TestHierarchyNodeSerialization:
    def test_roundtrip(self):
        original = HierarchyNode(
            entity_id="ent-001",
            parent_id="ent-000",
            children_ids=["ent-002", "ent-003"],
            depth=1,
            hierarchy_type=HierarchyType.CATEGORY,
        )
        data = original.to_dict()
        restored = HierarchyNode.from_dict(data)
        assert restored.entity_id == original.entity_id
        assert restored.parent_id == original.parent_id
        assert restored.children_ids == original.children_ids
        assert restored.depth == original.depth
        assert restored.hierarchy_type == HierarchyType.CATEGORY

    def test_roundtrip_root_node(self):
        original = HierarchyNode(entity_id="ent-root", parent_id=None, depth=0)
        data = original.to_dict()
        restored = HierarchyNode.from_dict(data)
        assert restored.parent_id is None


# === CKB-level serialize/deserialize tests ===


def _build_test_ckb() -> CompanyKnowledgeBase:
    """Build a realistic CKB for testing serialization."""
    ckb = CompanyKnowledgeBase()

    # Documents
    doc1 = Document(
        id="doc-001",
        filename="textbook.pdf",
        title="Medieval Lit",
        status=DocumentStatus.INDEXED,
        content_hash="hash1",
    )
    doc2 = Document(
        id="doc-002",
        filename="manual.pdf",
        title="Training Manual",
        status=DocumentStatus.INDEXED,
        content_hash="hash2",
    )
    ckb.documents[doc1.id] = doc1
    ckb.documents[doc2.id] = doc2
    ckb._doc_entity_index[doc1.id] = []
    ckb._doc_entity_index[doc2.id] = []

    # Entity type definitions
    ckb.entity_type_definitions = [
        EntityTypeDefinition(
            name="contesto_storico", bloom_default="understand", base_type="concept"
        ),
        EntityTypeDefinition(name="generi_letterari", bloom_default="analyze", base_type="concept"),
        EntityTypeDefinition(
            name="procedure_operative", bloom_default="apply", base_type="procedure"
        ),
    ]

    # Entities
    e1 = Entity(
        id="ent-001",
        canonical_name="Letteratura Medievale",
        entity_type="contesto_storico",
        definition="Studio della lit. medievale",
        aliases=["Lit. Medievale"],
        confidence=0.9,
        sources=[EntitySource(document_id="doc-001", page=1)],
    )
    e2 = Entity(
        id="ent-002",
        canonical_name="Dolce Stil Novo",
        entity_type="generi_letterari",
        definition="Movimento poetico del XIII secolo",
        confidence=0.85,
        sources=[EntitySource(document_id="doc-001", page=5)],
    )
    e3 = Entity(
        id="ent-003",
        canonical_name="Divina Commedia",
        entity_type="generi_letterari",
        definition="Opera di Dante Alighieri",
        aliases=["Commedia"],
        confidence=0.95,
        sources=[
            EntitySource(document_id="doc-001", page=10),
            EntitySource(document_id="doc-002", page=3),
        ],
    )
    for e in [e1, e2, e3]:
        ckb.add_entity(e)

    # Relations
    r1 = Relation(
        id="rel-001",
        source_entity_id="ent-001",
        target_entity_id="ent-002",
        relation_type=RelationType.RELATED_TO,
        confidence=0.8,
    )
    r2 = Relation(
        id="rel-002",
        source_entity_id="ent-002",
        target_entity_id="ent-003",
        relation_type=RelationType.PREREQUISITE,
        confidence=0.9,
        prerequisite_strength=PrerequisiteStrength.SOFT,
    )
    r3 = Relation(
        id="rel-003",
        source_entity_id="ent-003",
        target_entity_id="ent-001",
        relation_type=RelationType.PART_OF,
        confidence=0.7,
    )
    for r in [r1, r2, r3]:
        ckb.add_relation(r)

    # Chunks
    c1 = Chunk(
        id="chk-001",
        document_id="doc-001",
        content="Il Medioevo...",
        page=1,
        entity_ids=["ent-001", "ent-002"],
        concept_density=0.6,
        bloom_level_hint=BloomLevel.UNDERSTAND,
    )
    c2 = Chunk(
        id="chk-002",
        document_id="doc-001",
        content="Dante scrisse...",
        page=10,
        entity_ids=["ent-003"],
        concept_density=0.8,
        bloom_level_hint=BloomLevel.ANALYZE,
    )
    c3 = Chunk(
        id="chk-003",
        document_id="doc-002",
        content="La Commedia...",
        page=3,
        entity_ids=["ent-003", "ent-001"],
    )
    for c in [c1, c2, c3]:
        ckb.add_chunk(c)

    # Hierarchy
    ckb.hierarchy["ent-001"] = HierarchyNode(
        entity_id="ent-001",
        parent_id=None,
        children_ids=["ent-002", "ent-003"],
        depth=0,
        hierarchy_type=HierarchyType.DOMAIN,
    )
    ckb.hierarchy["ent-002"] = HierarchyNode(
        entity_id="ent-002",
        parent_id="ent-001",
        children_ids=[],
        depth=1,
        hierarchy_type=HierarchyType.CATEGORY,
    )
    ckb.hierarchy["ent-003"] = HierarchyNode(
        entity_id="ent-003",
        parent_id="ent-001",
        children_ids=[],
        depth=1,
        hierarchy_type=HierarchyType.CATEGORY,
    )

    # Glossary
    ckb.glossary["Letteratura Medievale"] = GlossaryEntry(
        term="Letteratura Medievale",
        definition="Studio della lit. medievale",
        entity_id="ent-001",
        related_terms=["Dolce Stil Novo"],
    )
    ckb.glossary["Divina Commedia"] = GlossaryEntry(
        term="Divina Commedia",
        definition="Opera di Dante",
        entity_id="ent-003",
        related_terms=["Letteratura Medievale"],
    )

    return ckb


class TestCKBSerialize:
    def test_serialize_produces_json_safe_dict(self):
        ckb = _build_test_ckb()
        data = ckb.serialize()
        json_str = json.dumps(data)
        assert isinstance(json_str, str)
        assert len(json_str) > 100

    def test_serialize_has_all_keys(self):
        ckb = _build_test_ckb()
        data = ckb.serialize()
        assert data["version"] == 1
        assert len(data["documents"]) == 2
        assert len(data["entities"]) == 3
        assert len(data["relations"]) == 3
        assert len(data["chunks"]) == 3
        assert len(data["entity_type_definitions"]) == 3
        assert len(data["hierarchy"]) == 3
        assert len(data["glossary"]) == 2


class TestCKBDeserialize:
    def test_deserialize_rebuilds_indices(self):
        ckb = _build_test_ckb()
        data = ckb.serialize()
        restored = CompanyKnowledgeBase.deserialize(data)

        # Name index works
        e = restored.find_entity_by_name("Letteratura Medievale")
        assert e is not None
        assert e.id == "ent-001"

        # Alias index works
        e2 = restored.find_entity_by_name("Lit. Medievale")
        assert e2 is not None
        assert e2.id == "ent-001"

        e3 = restored.find_entity_by_name("Commedia")
        assert e3 is not None
        assert e3.id == "ent-003"

    def test_deserialize_chunks_index(self):
        ckb = _build_test_ckb()
        data = ckb.serialize()
        restored = CompanyKnowledgeBase.deserialize(data)

        chunks = restored.get_chunks_for_entity("ent-003")
        chunk_ids = {c.id for c in chunks}
        assert "chk-002" in chunk_ids
        assert "chk-003" in chunk_ids

    def test_deserialize_relations(self):
        ckb = _build_test_ckb()
        data = ckb.serialize()
        restored = CompanyKnowledgeBase.deserialize(data)

        rels = restored.get_relations_for_entity("ent-002")
        assert len(rels) == 2  # rel-001 + rel-002


class TestCKBRoundTrip:
    def test_full_roundtrip_stats_match(self):
        original = _build_test_ckb()
        data = original.serialize()
        restored = CompanyKnowledgeBase.deserialize(data)

        assert original.stats() == restored.stats()

    def test_full_roundtrip_semantic_equality(self):
        original = _build_test_ckb()
        data = original.serialize()
        restored = CompanyKnowledgeBase.deserialize(data)

        # Entity data matches
        for eid, entity in original.entities.items():
            r = restored.entities[eid]
            assert r.canonical_name == entity.canonical_name
            assert r.entity_type == entity.entity_type
            assert r.definition == entity.definition
            assert r.aliases == entity.aliases
            assert r.confidence == entity.confidence
            assert len(r.sources) == len(entity.sources)

        # Relation data matches
        for rid, rel in original.relations.items():
            r = restored.relations[rid]
            assert r.source_entity_id == rel.source_entity_id
            assert r.target_entity_id == rel.target_entity_id
            assert r.relation_type == rel.relation_type
            assert r.prerequisite_strength == rel.prerequisite_strength

        # Chunk data matches
        for cid, chunk in original.chunks.items():
            r = restored.chunks[cid]
            assert r.content == chunk.content
            assert r.entity_ids == chunk.entity_ids
            assert r.bloom_level_hint == chunk.bloom_level_hint

        # Entity type definitions match
        assert len(restored.entity_type_definitions) == len(original.entity_type_definitions)
        for o, r in zip(original.entity_type_definitions, restored.entity_type_definitions):
            assert o.name == r.name
            assert o.bloom_default == r.bloom_default

        # Hierarchy matches
        for eid, node in original.hierarchy.items():
            r = restored.hierarchy[eid]
            assert r.parent_id == node.parent_id
            assert r.children_ids == node.children_ids
            assert r.depth == node.depth

        # Glossary matches
        for term, entry in original.glossary.items():
            r = restored.glossary[term]
            assert r.definition == entry.definition
            assert r.related_terms == entry.related_terms

    def test_double_roundtrip(self):
        """serialize → deserialize → serialize → deserialize should be stable."""
        ckb1 = _build_test_ckb()
        data1 = ckb1.serialize()
        ckb2 = CompanyKnowledgeBase.deserialize(data1)
        data2 = ckb2.serialize()
        ckb3 = CompanyKnowledgeBase.deserialize(data2)

        assert ckb2.stats() == ckb3.stats()
        assert data1 == data2
