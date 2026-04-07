"""Tests for V17 A3: cross-document validation."""

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.cross_doc_validator import CrossDocValidator
from vopa.v14.ingestion.pipeline import IngestionPipeline
from vopa.v14.models.ckb import Entity, EntitySource, Relation
from vopa.v14.models.enums import RelationType


class _NoopExtractor:
    def extract_entities(self, text: str, section: str, document_id: str):
        return []


class _NoopRelationExtractor:
    def extract_relations(self, entities, text: str, document_id: str):
        return []


def _add_entity(
    ckb: CompanyKnowledgeBase,
    *,
    entity_id: str,
    name: str,
    sources: list[tuple[str, str]],
) -> Entity:
    entity = Entity(
        id=entity_id,
        canonical_name=name,
        entity_type="concept",
        definition=f"Definizione di {name}",
        sources=[
            EntitySource(document_id=doc_id, raw_text=raw_text)
            for doc_id, raw_text in sources
        ],
    )
    return ckb.add_entity(entity)


def test_no_conflicts_when_cross_doc_text_is_consistent():
    ckb = CompanyKnowledgeBase()
    _add_entity(
        ckb,
        entity_id="e1",
        name="HACCP",
        sources=[
            ("doc-a", "controllo igienico sicurezza alimentare monitoraggio"),
            ("doc-b", "sicurezza alimentare monitoraggio e controllo igienico"),
        ],
    )

    report = CrossDocValidator(ckb).validate()

    assert report.entity_conflicts == []
    assert 0.0 <= report.quality_score <= 1.0


def test_definition_conflict_detected_with_low_overlap():
    ckb = CompanyKnowledgeBase()
    _add_entity(
        ckb,
        entity_id="e1",
        name="Sistema Qualita",
        sources=[
            ("doc-a", "protocollo microbiologico campionamento laboratorio"),
            ("doc-b", "processo onboarding dipendenti formazione commerciale"),
        ],
    )

    report = CrossDocValidator(ckb).validate()

    assert len(report.entity_conflicts) == 1
    assert report.entity_conflicts[0]["entity_name"] == "Sistema Qualita"


def test_dominant_doc_warning_when_one_doc_exceeds_80_percent():
    ckb = CompanyKnowledgeBase()
    for i in range(9):
        _add_entity(
            ckb,
            entity_id=f"d1-{i}",
            name=f"Entity D1 {i}",
            sources=[("doc-dominant", "contenuto dominante")],
        )
    _add_entity(
        ckb,
        entity_id="d2-0",
        name="Entity D2 0",
        sources=[("doc-minor", "contenuto minoritario")],
    )

    report = CrossDocValidator(ckb).validate()

    assert report.dominant_doc_warning is True
    assert report.coverage_balance["doc-dominant"] > 0.8


def test_coverage_balance_reports_ratios_per_document():
    ckb = CompanyKnowledgeBase()
    _add_entity(ckb, entity_id="a1", name="A1", sources=[("doc-a", "testo a")])
    _add_entity(ckb, entity_id="a2", name="A2", sources=[("doc-a", "testo a")])
    _add_entity(ckb, entity_id="b1", name="B1", sources=[("doc-b", "testo b")])
    _add_entity(ckb, entity_id="b2", name="B2", sources=[("doc-b", "testo b")])

    report = CrossDocValidator(ckb).validate()

    assert report.dominant_doc_warning is False
    assert abs(report.coverage_balance["doc-a"] - 0.5) < 0.01
    assert abs(report.coverage_balance["doc-b"] - 0.5) < 0.01


def test_orphan_entities_detected_when_no_cross_doc_relations():
    ckb = CompanyKnowledgeBase()
    e1 = _add_entity(
        ckb,
        entity_id="e1",
        name="Common A",
        sources=[("doc-a", "contesto comune")],
    )
    e2 = _add_entity(
        ckb,
        entity_id="e2",
        name="Common B",
        sources=[("doc-b", "contesto comune")],
    )
    orphan = _add_entity(
        ckb,
        entity_id="e3",
        name="Isolated",
        sources=[("doc-a", "elemento isolato")],
    )

    ckb.add_relation(
        Relation(
            source_entity_id=e1.id,
            target_entity_id=e2.id,
            relation_type=RelationType.RELATED_TO,
            confidence=0.8,
        )
    )

    report = CrossDocValidator(ckb).validate()

    assert orphan.id in report.orphan_entities
    assert e1.id not in report.orphan_entities


def test_pipeline_ingest_files_with_validation_adds_report(tmp_path):
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=_NoopExtractor(),
        relation_extractor=_NoopRelationExtractor(),
    )

    doc_a = tmp_path / "a.md"
    doc_b = tmp_path / "b.md"
    doc_a.write_text("DOC A", encoding="utf-8")
    doc_b.write_text("DOC B", encoding="utf-8")

    report = pipeline.ingest_files(
        [
            {"path": str(doc_a), "priority": "primary"},
            {"path": str(doc_b), "priority": "supporting"},
        ],
        validate_cross_doc=True,
    )

    assert report["total_docs"] == 2
    assert "cross_doc_report" in report
    assert "quality_score" in report["cross_doc_report"]
