"""Tests for V17 A2: batch ingestion interface."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.cli.commands import cmd_ingest
from vopa.v14.ingestion.pipeline import IngestionPipeline
from vopa.v14.services.ingestion_service import IngestionService
from vopa.v14.storage.sqlite_store import SQLiteCKBStore


class _BatchEntityExtractor:
    """Deterministic extractor used to test cross-document behavior."""

    def extract_entities(self, text: str, section: str, document_id: str):
        entities = []
        if "COMMON" in text:
            entities.append(
                {
                    "canonical_name": "Common Entity",
                    "entity_type": "concept",
                    "definition": "Common definition",
                    "aliases": [],
                    "confidence": 0.9,
                }
            )
        if "DOC_A" in text:
            entities.append(
                {
                    "canonical_name": "Unique A",
                    "entity_type": "concept",
                    "definition": "A-specific",
                    "aliases": [],
                    "confidence": 0.9,
                }
            )
        if "DOC_B" in text:
            entities.append(
                {
                    "canonical_name": "Unique B",
                    "entity_type": "concept",
                    "definition": "B-specific",
                    "aliases": [],
                    "confidence": 0.9,
                }
            )
        return entities


class _NoopRelationExtractor:
    def extract_relations(self, entities, text: str, document_id: str):
        return []


@pytest.fixture
def batch_pipeline():
    ckb = CompanyKnowledgeBase()
    return IngestionPipeline(
        ckb=ckb,
        entity_extractor=_BatchEntityExtractor(),
        relation_extractor=_NoopRelationExtractor(),
    )


def test_ingest_files_two_docs_returns_aggregate_report(batch_pipeline, tmp_path: Path):
    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("DOC_A COMMON", encoding="utf-8")
    doc_b.write_text("DOC_B COMMON", encoding="utf-8")

    report = batch_pipeline.ingest_files(
        [
            {"path": str(doc_a), "priority": "primary"},
            {"path": str(doc_b), "priority": "supporting"},
        ]
    )

    assert report["total_docs"] == 2
    assert report["total_entities"] >= 3
    assert report["total_relations"] == 0
    assert len(report["per_doc_stats"]) == 2


def test_batch_ingestion_deduplicates_cross_document_entities(batch_pipeline, tmp_path: Path):
    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("DOC_A COMMON", encoding="utf-8")
    doc_b.write_text("DOC_B COMMON", encoding="utf-8")

    batch_pipeline.ingest_files(
        [
            {"path": str(doc_a), "priority": "primary"},
            {"path": str(doc_b), "priority": "supporting"},
        ]
    )

    common = batch_pipeline.ckb.find_entity_by_name("Common Entity")
    assert common is not None
    assert len(common.sources) == 2
    assert len(batch_pipeline.ckb.entities) == 3  # common + unique A + unique B


def test_batch_priority_uses_supporting_without_overriding_primary(tmp_path: Path):
    class _PriorityExtractor:
        def extract_entities(self, text: str, section: str, document_id: str):
            if "A" in text:
                definition = "Primary definition"
            else:
                definition = "Supporting definition that should not win"
            return [
                {
                    "canonical_name": "Shared",
                    "entity_type": "concept",
                    "definition": definition,
                    "aliases": [],
                    "confidence": 0.8,
                }
            ]

    pipeline = IngestionPipeline(
        ckb=CompanyKnowledgeBase(),
        entity_extractor=_PriorityExtractor(),
        relation_extractor=_NoopRelationExtractor(),
    )

    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("A", encoding="utf-8")
    doc_b.write_text("B", encoding="utf-8")

    pipeline.ingest_files(
        [
            {"path": str(doc_a), "priority": "primary"},
            {"path": str(doc_b), "priority": "supporting"},
        ]
    )

    shared = pipeline.ckb.find_entity_by_name("Shared")
    assert shared is not None
    assert shared.definition == "Primary definition"


def test_ingestion_service_batch_mode_saves_ckb(tmp_path: Path):
    store = SQLiteCKBStore(":memory:")
    pipeline = IngestionPipeline(
        ckb=CompanyKnowledgeBase(),
        entity_extractor=_BatchEntityExtractor(),
        relation_extractor=_NoopRelationExtractor(),
    )
    service = IngestionService(pipeline=pipeline, store=store)

    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("DOC_A COMMON", encoding="utf-8")
    doc_b.write_text("DOC_B COMMON", encoding="utf-8")

    ckb_id = service.ingest_and_save(
        [
            {"path": str(doc_a), "priority": "primary"},
            {"path": str(doc_b), "priority": "supporting"},
        ],
        name="batch-test",
    )

    assert store.exists(ckb_id)
    ckb, metadata = store.load(ckb_id)
    assert metadata.name == "batch-test"
    assert ckb.stats()["entities"] == 3
    store.close()


def test_ingestion_service_single_file_backward_compat(tmp_path: Path):
    store = SQLiteCKBStore(":memory:")
    pipeline = IngestionPipeline(
        ckb=CompanyKnowledgeBase(),
        entity_extractor=_BatchEntityExtractor(),
        relation_extractor=_NoopRelationExtractor(),
    )
    service = IngestionService(pipeline=pipeline, store=store)

    doc_a = tmp_path / "a.md"
    doc_a.write_text("DOC_A COMMON", encoding="utf-8")

    ckb_id = service.ingest_and_save(str(doc_a), name="single-test")
    assert store.exists(ckb_id)
    store.close()


def test_cmd_ingest_accepts_multiple_files(tmp_path: Path, capsys):
    store = SQLiteCKBStore(":memory:")

    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("DOC_A COMMON", encoding="utf-8")
    doc_b.write_text("DOC_B COMMON", encoding="utf-8")

    args = SimpleNamespace(
        db=None,
        pdf_paths=[str(doc_a), str(doc_b)],
        pages=None,
        priorities="primary,supporting",
        parser=None,
        name="cli-batch",
        model=None,
        no_normalize=True,
        ocr_backend="mock",
    )

    with (
        patch("vopa.v14.cli.commands._get_store", return_value=store),
        patch.object(store, "close"),
    ):
        cmd_ingest(args)

    out = capsys.readouterr().out
    assert "saved (2 doc)" in out
    entries = store.list()
    assert len(entries) == 1


def test_cmd_ingest_priorities_length_mismatch_raises(tmp_path: Path):
    store = SQLiteCKBStore(":memory:")

    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("DOC_A", encoding="utf-8")
    doc_b.write_text("DOC_B", encoding="utf-8")

    args = SimpleNamespace(
        db=None,
        pdf_paths=[str(doc_a), str(doc_b)],
        pages=None,
        priorities="primary",
        parser=None,
        name="cli-batch",
        model=None,
        no_normalize=True,
        ocr_backend="mock",
    )

    with (
        patch("vopa.v14.cli.commands._get_store", return_value=store),
        patch.object(store, "close"),
    ):
        with pytest.raises(ValueError):
            cmd_ingest(args)


def test_cmd_ingest_defaults_all_primary_when_priorities_missing(tmp_path: Path, capsys):
    store = SQLiteCKBStore(":memory:")

    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("DOC_A COMMON", encoding="utf-8")
    doc_b.write_text("DOC_B COMMON", encoding="utf-8")

    args = SimpleNamespace(
        db=None,
        pdf_paths=[str(doc_a), str(doc_b)],
        pages=None,
        priorities="",
        parser=None,
        name="cli-batch-default",
        model=None,
        no_normalize=True,
        ocr_backend="mock",
    )

    with (
        patch("vopa.v14.cli.commands._get_store", return_value=store),
        patch.object(store, "close"),
    ):
        cmd_ingest(args)

    out = capsys.readouterr().out
    assert "saved (2 doc)" in out


def test_report_contains_per_document_stats(batch_pipeline, tmp_path: Path):
    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("DOC_A COMMON", encoding="utf-8")
    doc_b.write_text("DOC_B COMMON", encoding="utf-8")

    report = batch_pipeline.ingest_files(
        [
            {"path": str(doc_a), "priority": "primary"},
            {"path": str(doc_b), "priority": "supporting"},
        ]
    )

    per_doc_stats = report["per_doc_stats"]
    assert per_doc_stats[0]["path"] == str(doc_a)
    assert per_doc_stats[1]["path"] == str(doc_b)
    assert {item["priority"] for item in per_doc_stats} == {"primary", "supporting"}
