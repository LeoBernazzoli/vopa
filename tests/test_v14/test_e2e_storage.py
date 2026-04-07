"""E2E tests for CKB storage round-trip: ingest → save → load → generate."""

import time
from pathlib import Path

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.factory import (
    create_ingestion_pipeline,
    create_generation_pipeline,
    create_sqlite_store,
    create_ingestion_service,
    create_generation_service,
)
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.models.config import CourseConfig, Audience, Scope, ScopeDocument, Structure
from vopa.v14.models.enums import DocumentPriority, Seniority
from vopa.v14.storage.metadata import CKBMetadata
from vopa.v14.storage.sqlite_store import SQLiteCKBStore

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _ingest_fixture(ckb: CompanyKnowledgeBase) -> list:
    """Ingest 3 fixture docs into CKB using simple extractors."""
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
    )
    docs = []
    for fixture_file, title in [
        ("doc_haccp.md", "Sistema HACCP"),
        ("doc_sicurezza.md", "Sicurezza sul Lavoro"),
        ("doc_qualita.md", "Gestione Qualità"),
    ]:
        text = (FIXTURES_DIR / fixture_file).read_text(encoding="utf-8")
        doc = pipeline.ingest_text(text, title=title)
        docs.append(doc)
    return docs


def _make_config(doc_ids: list[str]) -> CourseConfig:
    return CourseConfig(
        title="Test Course",
        language="it",
        audience=Audience(
            role="operatore",
            seniority=Seniority.MID,
            department="Operations",
            learning_context="Formazione",
        ),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=did, priority=DocumentPriority.PRIMARY)
                for did in doc_ids
            ],
        ),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=3,
        ),
    )


class TestE2EStorageRoundTrip:
    """Full round-trip: ingest → save → load → verify CKB is identical."""

    def test_save_load_preserves_ckb(self):
        # 1. Ingest
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture(ckb)
        original_stats = ckb.stats()

        # 2. Save
        store = SQLiteCKBStore(":memory:")
        metadata = CKBMetadata.from_ckb(
            ckb, name="test-roundtrip", source_filename="fixtures",
        )
        ckb_id = store.save(ckb, metadata)

        # 3. Load
        loaded_ckb, loaded_meta = store.load(ckb_id)

        # 4. Verify
        assert loaded_ckb.stats() == original_stats
        assert loaded_meta.n_entities == original_stats["entities"]
        assert loaded_meta.n_relations == original_stats["relations"]
        assert loaded_meta.n_chunks == original_stats["chunks"]

        # Verify indices work
        for name in [e.canonical_name for e in ckb.entities.values()]:
            assert loaded_ckb.find_entity_by_name(name) is not None

        store.close()

    def test_save_load_generate_produces_package(self):
        # 1. Ingest
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture(ckb)

        # 2. Save
        store = SQLiteCKBStore(":memory:")
        metadata = CKBMetadata.from_ckb(ckb, source_filename="fixtures")
        ckb_id = store.save(ckb, metadata)

        # 3. Load
        loaded_ckb, _ = store.load(ckb_id)

        # 4. Generate from loaded CKB
        doc_ids = list(loaded_ckb.documents.keys())
        config = _make_config(doc_ids)
        gen = CourseGenerationPipeline(ckb=loaded_ckb, llm=None)
        package = gen.generate_full(config)

        assert len(package.modules) > 0

        store.close()

    def test_direct_vs_stored_generation_equivalent(self):
        """Verify that generating from direct CKB vs loaded CKB produces same structure."""
        # Ingest once
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture(ckb)
        doc_ids = list(ckb.documents.keys())
        config = _make_config(doc_ids)

        # Direct generation
        gen_direct = CourseGenerationPipeline(ckb=ckb, llm=None)
        pkg_direct = gen_direct.generate_full(config)

        # Save → load → generate
        store = SQLiteCKBStore(":memory:")
        metadata = CKBMetadata.from_ckb(ckb, source_filename="fixtures")
        ckb_id = store.save(ckb, metadata)
        loaded_ckb, _ = store.load(ckb_id)

        gen_stored = CourseGenerationPipeline(ckb=loaded_ckb, llm=None)
        pkg_stored = gen_stored.generate_full(config)

        # Same number of modules
        assert len(pkg_direct.modules) == len(pkg_stored.modules)
        # Same module titles
        direct_titles = sorted(m.title for m in pkg_direct.modules)
        stored_titles = sorted(m.title for m in pkg_stored.modules)
        assert direct_titles == stored_titles

        store.close()


class TestServiceLayer:
    """Test IngestionService and GenerationService via factory."""

    def test_factory_creates_store(self):
        store = create_sqlite_store(":memory:")
        assert store is not None
        store.close()

    def test_factory_creates_ingestion_service(self):
        store = SQLiteCKBStore(":memory:")
        svc = create_ingestion_service(store=store)
        assert svc is not None
        assert svc.store is store
        store.close()

    def test_factory_creates_generation_service(self):
        store = SQLiteCKBStore(":memory:")
        svc = create_generation_service(store=store)
        assert svc is not None
        assert svc.store is store
        store.close()


class TestStoragePerformance:
    """Verify save/load/list meet performance targets (RNF-1)."""

    def test_save_under_2_seconds(self):
        ckb = CompanyKnowledgeBase()
        _ingest_fixture(ckb)

        store = SQLiteCKBStore(":memory:")
        metadata = CKBMetadata.from_ckb(ckb, source_filename="fixtures")

        t0 = time.time()
        store.save(ckb, metadata)
        elapsed = time.time() - t0

        assert elapsed < 2.0, f"Save took {elapsed:.2f}s (target: <2s)"
        store.close()

    def test_load_under_1_second(self):
        ckb = CompanyKnowledgeBase()
        _ingest_fixture(ckb)

        store = SQLiteCKBStore(":memory:")
        metadata = CKBMetadata.from_ckb(ckb, source_filename="fixtures")
        ckb_id = store.save(ckb, metadata)

        t0 = time.time()
        store.load(ckb_id)
        elapsed = time.time() - t0

        assert elapsed < 1.0, f"Load took {elapsed:.2f}s (target: <1s)"
        store.close()

    def test_list_under_100ms(self):
        store = SQLiteCKBStore(":memory:")

        # Save 10 CKBs
        for i in range(10):
            ckb = CompanyKnowledgeBase()
            _ingest_fixture(ckb)
            metadata = CKBMetadata.from_ckb(ckb, name=f"perf-{i}", source_filename="fixtures")
            store.save(ckb, metadata)

        t0 = time.time()
        result = store.list()
        elapsed = time.time() - t0

        assert len(result) == 10
        assert elapsed < 0.1, f"List took {elapsed:.3f}s (target: <100ms)"
        store.close()
