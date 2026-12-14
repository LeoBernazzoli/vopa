"""Execution-path tests for v14 ingestion/generation services."""

from pathlib import Path

import pytest

from vopa.v14.factory import create_generation_service, create_ingestion_service
from vopa.v14.models.config import Audience, CourseConfig, Scope, ScopeDocument, Structure
from vopa.v14.models.enums import DocumentPriority, Seniority
from vopa.v14.storage.sqlite_store import SQLiteCKBStore

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _build_config(doc_ids: list[str]) -> CourseConfig:
    return CourseConfig(
        title="Service Test",
        language="it",
        audience=Audience(role="studente", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY)
                for doc_id in doc_ids
            ]
        ),
        structure=Structure(target_duration_minutes=20, max_modules=3),
    )


class TestServicesExecution:
    def test_ingestion_service_ingest_and_save(self):
        store = SQLiteCKBStore(":memory:")
        service = create_ingestion_service(store=store, normalize_entities=False)

        ckb_id = service.ingest_and_save(
            str(FIXTURES_DIR / "doc_haccp.md"),
            name="svc-ingest",
            parser_used="plain",
        )

        assert store.exists(ckb_id)
        ckb, metadata = store.load(ckb_id)
        assert metadata.name == "svc-ingest"
        assert ckb.stats()["entities"] > 0
        store.close()

    def test_generation_service_generate_from_stored(self):
        store = SQLiteCKBStore(":memory:")
        ingest_service = create_ingestion_service(store=store, normalize_entities=False)
        ckb_id = ingest_service.ingest_and_save(str(FIXTURES_DIR / "doc_haccp.md"), name="svc-gen")
        ckb, _ = store.load(ckb_id)

        service = create_generation_service(store=store)
        config = _build_config(list(ckb.documents.keys()))
        package = service.generate_from_stored(ckb_id, config)

        assert len(package.modules) > 0
        store.close()

    def test_service_round_trip(self):
        store = SQLiteCKBStore(":memory:")
        ingest_service = create_ingestion_service(store=store, normalize_entities=False)
        ckb_id = ingest_service.ingest_and_save(
            str(FIXTURES_DIR / "doc_qualita.md"), name="svc-roundtrip"
        )
        ckb, _ = store.load(ckb_id)

        generation_service = create_generation_service(store=store)
        config = _build_config(list(ckb.documents.keys()))
        package = generation_service.generate_from_stored(ckb_id, config)

        assert package.generated_at is not None
        assert len(package.modules) > 0
        store.close()

    def test_ingestion_service_file_not_found(self):
        store = SQLiteCKBStore(":memory:")
        service = create_ingestion_service(store=store)
        with pytest.raises(FileNotFoundError):
            service.ingest_and_save("tests/test_v14/fixtures/not_found.md")
        store.close()
