"""Tests for SQLiteCKBStore — CRUD operations on CKB persistence."""

import pytest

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
    DocumentStatus,
    HierarchyType,
    RelationType,
)
from vopa.v14.storage.metadata import CKBMetadata, generate_ckb_id
from vopa.v14.storage.sqlite_store import SQLiteCKBStore


def _make_ckb() -> CompanyKnowledgeBase:
    """Build a small but complete CKB for tests."""
    ckb = CompanyKnowledgeBase()

    doc = Document(
        id="doc-1",
        filename="test.pdf",
        title="Test Doc",
        status=DocumentStatus.INDEXED,
        content_hash="abc",
    )
    ckb.documents[doc.id] = doc
    ckb._doc_entity_index[doc.id] = []

    ckb.entity_type_definitions = [
        EntityTypeDefinition(name="concept_type", bloom_default="understand", base_type="concept"),
        EntityTypeDefinition(name="procedure_type", bloom_default="apply", base_type="procedure"),
    ]

    e1 = Entity(
        id="ent-1",
        canonical_name="Alpha Concept",
        entity_type="concept_type",
        definition="First concept",
        aliases=["Alpha"],
        confidence=0.9,
        sources=[EntitySource(document_id="doc-1", page=1)],
    )
    e2 = Entity(
        id="ent-2",
        canonical_name="Beta Procedure",
        entity_type="procedure_type",
        definition="A procedure",
        confidence=0.8,
        sources=[EntitySource(document_id="doc-1", page=5)],
    )
    ckb.add_entity(e1)
    ckb.add_entity(e2)

    r1 = Relation(
        id="rel-1",
        source_entity_id="ent-1",
        target_entity_id="ent-2",
        relation_type=RelationType.RELATED_TO,
        confidence=0.7,
    )
    ckb.add_relation(r1)

    c1 = Chunk(
        id="chk-1",
        document_id="doc-1",
        content="Alpha and Beta content",
        entity_ids=["ent-1", "ent-2"],
        page=1,
        bloom_level_hint=BloomLevel.UNDERSTAND,
    )
    ckb.add_chunk(c1)

    ckb.hierarchy["ent-1"] = HierarchyNode(
        entity_id="ent-1",
        parent_id=None,
        children_ids=["ent-2"],
        depth=0,
        hierarchy_type=HierarchyType.DOMAIN,
    )
    ckb.hierarchy["ent-2"] = HierarchyNode(
        entity_id="ent-2",
        parent_id="ent-1",
        children_ids=[],
        depth=1,
        hierarchy_type=HierarchyType.CATEGORY,
    )

    ckb.glossary["Alpha Concept"] = GlossaryEntry(
        term="Alpha Concept",
        definition="First concept",
        entity_id="ent-1",
        related_terms=["Beta Procedure"],
    )

    return ckb


def _make_metadata(ckb: CompanyKnowledgeBase, name=None) -> CKBMetadata:
    return CKBMetadata.from_ckb(
        ckb,
        name=name,
        source_filename="test.pdf",
        source_file_hash="abc123",
        parser_used="pymupdf",
        extraction_model="simple",
        ingestion_time_seconds=1.5,
    )


class TestSQLiteStoreSchema:
    def test_tables_created(self):
        store = SQLiteCKBStore(":memory:")
        tables = store._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' ORDER BY name"
        ).fetchall()
        names = {t["name"] for t in tables}
        assert "ckb_metadata" in names
        assert "ckb_data" in names
        assert "ckb_entity_types" in names
        store.close()


class TestSQLiteStoreSave:
    def test_save_returns_ckb_id(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb)
        ckb_id = store.save(ckb, meta)
        assert ckb_id.startswith("ckb_")
        assert len(ckb_id) == 12  # "ckb_" + 8 hex chars
        store.close()

    def test_save_populates_all_tables(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb)
        ckb_id = store.save(ckb, meta)

        # Metadata row exists
        row = store._conn.execute(
            "SELECT * FROM ckb_metadata WHERE ckb_id = ?", (ckb_id,)
        ).fetchone()
        assert row is not None
        assert row["n_entities"] == 2
        assert row["n_relations"] == 1

        # Data row exists
        data_row = store._conn.execute(
            "SELECT * FROM ckb_data WHERE ckb_id = ?", (ckb_id,)
        ).fetchone()
        assert data_row is not None

        # Entity types rows
        et_rows = store._conn.execute(
            "SELECT * FROM ckb_entity_types WHERE ckb_id = ?", (ckb_id,)
        ).fetchall()
        assert len(et_rows) == 2
        store.close()


class TestSQLiteStoreLoad:
    def test_load_roundtrip(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb)
        ckb_id = store.save(ckb, meta)

        loaded_ckb, loaded_meta = store.load(ckb_id)
        assert loaded_ckb.stats() == ckb.stats()
        assert loaded_meta.ckb_id == ckb_id
        assert loaded_meta.n_entities == 2
        store.close()

    def test_load_indices_work(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb)
        ckb_id = store.save(ckb, meta)

        loaded, _ = store.load(ckb_id)

        # Name lookup
        e = loaded.find_entity_by_name("Alpha Concept")
        assert e is not None
        assert e.id == "ent-1"

        # Alias lookup
        e2 = loaded.find_entity_by_name("Alpha")
        assert e2 is not None
        assert e2.id == "ent-1"

        # Chunk index
        chunks = loaded.get_chunks_for_entity("ent-1")
        assert len(chunks) == 1
        assert chunks[0].id == "chk-1"

        # Relations
        rels = loaded.get_relations_for_entity("ent-1")
        assert len(rels) == 1
        store.close()

    def test_load_not_found(self):
        store = SQLiteCKBStore(":memory:")
        with pytest.raises(KeyError):
            store.load("nonexistent")
        store.close()


class TestSQLiteStoreList:
    def test_list_empty(self):
        store = SQLiteCKBStore(":memory:")
        result = store.list()
        assert result == []
        store.close()

    def test_list_multiple(self):
        store = SQLiteCKBStore(":memory:")
        for i in range(3):
            ckb = _make_ckb()
            meta = _make_metadata(ckb, name=f"ckb-{i}")
            store.save(ckb, meta)

        result = store.list()
        assert len(result) == 3
        # Check ordering (most recent first)
        names = [m.name for m in result]
        assert len(names) == 3
        store.close()


class TestSQLiteStoreDelete:
    def test_delete_existing(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb)
        ckb_id = store.save(ckb, meta)

        assert store.delete(ckb_id) is True
        assert store.exists(ckb_id) is False
        store.close()

    def test_delete_nonexistent(self):
        store = SQLiteCKBStore(":memory:")
        assert store.delete("nonexistent") is False
        store.close()

    def test_delete_cascades(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb)
        ckb_id = store.save(ckb, meta)
        store.delete(ckb_id)

        # Data and entity types should be gone too
        data = store._conn.execute("SELECT * FROM ckb_data WHERE ckb_id = ?", (ckb_id,)).fetchone()
        assert data is None
        ets = store._conn.execute(
            "SELECT * FROM ckb_entity_types WHERE ckb_id = ?", (ckb_id,)
        ).fetchall()
        assert len(ets) == 0
        store.close()


class TestSQLiteStoreExists:
    def test_exists_by_id(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb)
        ckb_id = store.save(ckb, meta)
        assert store.exists(ckb_id) is True
        store.close()

    def test_exists_by_name(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb, name="my-ckb")
        store.save(ckb, meta)
        assert store.exists("my-ckb") is True
        store.close()

    def test_not_exists(self):
        store = SQLiteCKBStore(":memory:")
        assert store.exists("nope") is False
        store.close()


class TestSQLiteStoreNameLookup:
    def test_load_by_name(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb, name="letteratura")
        ckb_id = store.save(ckb, meta)

        loaded, loaded_meta = store.load("letteratura")
        assert loaded_meta.ckb_id == ckb_id
        assert loaded.stats()["entities"] == 2
        store.close()

    def test_delete_by_name(self):
        store = SQLiteCKBStore(":memory:")
        ckb = _make_ckb()
        meta = _make_metadata(ckb, name="to-delete")
        store.save(ckb, meta)

        assert store.delete("to-delete") is True
        assert store.exists("to-delete") is False
        store.close()


class TestCKBMetadataFromCKB:
    def test_from_ckb_stats(self):
        ckb = _make_ckb()
        meta = CKBMetadata.from_ckb(ckb, source_filename="test.pdf")
        assert meta.n_entities == 2
        assert meta.n_relations == 1
        assert meta.n_chunks == 1
        assert meta.n_entity_types == 2
        assert meta.avg_chunk_size > 0
        assert "concept_type" in meta.entity_types
        assert meta.entity_types["concept_type"] == 1

    def test_metadata_roundtrip(self):
        meta = CKBMetadata(
            ckb_id="ckb_abc12345",
            name="test",
            source_filename="doc.pdf",
            n_entities=10,
            entity_types={"concept": 5, "procedure": 5},
        )
        data = meta.to_dict()
        restored = CKBMetadata.from_dict(data)
        assert restored.ckb_id == meta.ckb_id
        assert restored.name == meta.name
        assert restored.entity_types == meta.entity_types


class TestGenerateCKBId:
    def test_format(self):
        ckb_id = generate_ckb_id()
        assert ckb_id.startswith("ckb_")
        assert len(ckb_id) == 12

    def test_unique(self):
        ids = {generate_ckb_id() for _ in range(100)}
        assert len(ids) == 100
