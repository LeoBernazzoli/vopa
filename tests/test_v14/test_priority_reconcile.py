"""Tests for V17 A1: priority-aware entity reconciliation."""

from pathlib import Path

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import IngestionPipeline
from vopa.v14.models.ckb import EntitySource


class _SingleEntityExtractor:
    """Deterministic extractor for reconcile priority tests."""

    def extract_entities(self, text: str, section: str, document_id: str):
        if "PRIMARY_TEXT" in text:
            definition = "Primary definition"
        elif "PRIMARY_SHORT" in text:
            definition = "Short"
        elif "PRIMARY_LONG" in text:
            definition = "A much longer primary definition used for merge checks"
        elif "SUPPORTING_TEXT" in text:
            definition = "Supporting definition that should not win"
        elif "SUPPORTING_LONG" in text:
            definition = "A very long supporting definition that should never override primary"
        else:
            definition = "Default definition"

        return [
            {
                "canonical_name": "Shared Entity",
                "entity_type": "concept",
                "definition": definition,
                "aliases": [],
                "confidence": 0.9,
            }
        ]


class _NoopRelationExtractor:
    def extract_relations(self, entities, text: str, document_id: str):
        return []


def test_primary_override_existing_supporting() -> None:
    ckb = CompanyKnowledgeBase()

    supporting = ckb.reconcile_entity(
        canonical_name="Shared Entity",
        entity_type="concept",
        definition="Supporting definition",
        source=EntitySource(document_id="doc-supporting"),
        source_priority="supporting",
    )
    primary = ckb.reconcile_entity(
        canonical_name="Shared Entity",
        entity_type="concept",
        definition="Primary definition",
        source=EntitySource(document_id="doc-primary"),
        source_priority="primary",
    )

    assert supporting.id == primary.id
    assert primary.definition == "Primary definition"
    assert primary.winning_source_id == "doc-primary"
    assert primary.definition_source == "doc-primary"


def test_supporting_does_not_override_primary() -> None:
    ckb = CompanyKnowledgeBase()

    ckb.reconcile_entity(
        canonical_name="Shared Entity",
        entity_type="concept",
        definition="Primary definition",
        source=EntitySource(document_id="doc-primary"),
        source_priority="primary",
    )
    merged = ckb.reconcile_entity(
        canonical_name="Shared Entity",
        entity_type="concept",
        definition="A very long supporting definition that should never override primary",
        source=EntitySource(document_id="doc-supporting"),
        source_priority="supporting",
    )

    assert merged.definition == "Primary definition"
    assert merged.winning_source_id == "doc-primary"
    assert len(merged.sources) == 2


def test_same_priority_merge_keeps_richer_definition() -> None:
    ckb = CompanyKnowledgeBase()

    ckb.reconcile_entity(
        canonical_name="Shared Entity",
        entity_type="concept",
        definition="Short",
        source=EntitySource(document_id="doc-a"),
        source_priority="primary",
    )
    merged = ckb.reconcile_entity(
        canonical_name="Shared Entity",
        entity_type="concept",
        definition="A much longer primary definition used for merge checks",
        source=EntitySource(document_id="doc-b"),
        source_priority="primary",
    )

    assert merged.definition == "A much longer primary definition used for merge checks"
    assert merged.winning_source_id == "doc-b"


def test_winning_source_tracked_on_new_entity() -> None:
    ckb = CompanyKnowledgeBase()
    entity = ckb.reconcile_entity(
        canonical_name="Net New",
        entity_type="concept",
        definition="Definition",
        source=EntitySource(document_id="doc-1"),
        source_priority="supporting",
    )
    assert entity.winning_source_id == "doc-1"


def test_backward_compat_without_priority_argument() -> None:
    ckb = CompanyKnowledgeBase()

    ckb.reconcile_entity(
        canonical_name="Shared Entity",
        entity_type="concept",
        definition="Short",
        source=EntitySource(document_id="doc-a"),
    )
    merged = ckb.reconcile_entity(
        canonical_name="Shared Entity",
        entity_type="concept",
        definition="A much longer primary definition used for merge checks",
        source=EntitySource(document_id="doc-b"),
    )

    assert merged.definition == "A much longer primary definition used for merge checks"
    assert merged.winning_source_id == "doc-b"


def test_pipeline_priority_primary_overrides_supporting(tmp_path: Path) -> None:
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=_SingleEntityExtractor(),
        relation_extractor=_NoopRelationExtractor(),
    )

    supporting_path = tmp_path / "supporting.txt"
    supporting_path.write_text("SUPPORTING_TEXT", encoding="utf-8")
    primary_path = tmp_path / "primary.txt"
    primary_path.write_text("PRIMARY_TEXT", encoding="utf-8")

    pipeline.ingest_file(str(supporting_path), document_priority="supporting")
    pipeline.ingest_file(str(primary_path), document_priority="primary")

    entity = ckb.find_entity_by_name("Shared Entity")
    assert entity is not None
    assert entity.definition == "Primary definition"
    assert entity.winning_source_id is not None


def test_pipeline_priority_supporting_does_not_override_primary(tmp_path: Path) -> None:
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=_SingleEntityExtractor(),
        relation_extractor=_NoopRelationExtractor(),
    )

    primary_path = tmp_path / "primary.txt"
    primary_path.write_text("PRIMARY_TEXT", encoding="utf-8")
    supporting_path = tmp_path / "supporting_long.txt"
    supporting_path.write_text("SUPPORTING_LONG", encoding="utf-8")

    pipeline.ingest_file(str(primary_path), document_priority="primary")
    pipeline.ingest_file(str(supporting_path), document_priority="supporting")

    entity = ckb.find_entity_by_name("Shared Entity")
    assert entity is not None
    assert entity.definition == "Primary definition"


def test_pipeline_default_priority_is_primary(tmp_path: Path) -> None:
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=_SingleEntityExtractor(),
        relation_extractor=_NoopRelationExtractor(),
    )

    short_path = tmp_path / "short.txt"
    short_path.write_text("PRIMARY_SHORT", encoding="utf-8")
    long_path = tmp_path / "long.txt"
    long_path.write_text("PRIMARY_LONG", encoding="utf-8")

    pipeline.ingest_file(str(short_path))
    pipeline.ingest_file(str(long_path))

    entity = ckb.find_entity_by_name("Shared Entity")
    assert entity is not None
    assert entity.definition == "A much longer primary definition used for merge checks"
