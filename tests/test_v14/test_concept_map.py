"""Tests for concept map output format."""

from pathlib import Path

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.models.runtime import ConceptMapPackage

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _build_concept_map(mock_embeddings):
    """Ingest fixture docs and generate a ConceptMapPackage."""
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
        embedding_provider=mock_embeddings,
    )
    docs = []
    for fixture_file, title in [
        ("doc_haccp.md", "Sistema HACCP"),
        ("doc_sicurezza.md", "Sicurezza sul Lavoro"),
        ("doc_qualita.md", "Gestione Qualità"),
    ]:
        filepath = FIXTURES_DIR / fixture_file
        text = filepath.read_text(encoding="utf-8")
        doc = pipeline.ingest_text(text, title=title)
        docs.append(doc)

    from vopa.v14.models.config import (
        Audience,
        CourseAssessment,
        CourseConfig,
        ModuleFormat,
        Scope,
        ScopeDocument,
        Structure,
        VoiceConfig,
    )
    from vopa.v14.models.enums import (
        AssessmentStyle,
        CheckFrequency,
        CourseDifficulty,
        DocumentPriority,
        InteractionLevel,
        Seniority,
        Tone,
        VoiceFlexibility,
    )

    config = CourseConfig(
        title="Mappa Concettuale Sicurezza",
        language="it",
        output_format="concept_map",
        audience=Audience(
            role="responsabile qualità",
            seniority=Seniority.MID,
            department="Qualità",
            learning_context="Visualizzazione concetti",
        ),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=d.id, priority=DocumentPriority.PRIMARY)
                for d in docs
            ],
        ),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=5,
            difficulty=CourseDifficulty.INTERMEDIATE,
            module_format=ModuleFormat(
                include_hook=False,
                include_practice=False,
                include_recap=False,
                check_frequency=CheckFrequency.PER_CONCEPT,
            ),
        ),
        voice=VoiceConfig(
            tone=Tone.PROFESSIONAL,
            interaction_level=InteractionLevel.MEDIUM,
            flexibility=VoiceFlexibility.BALANCED,
        ),
        assessment=CourseAssessment(
            assessment_style=AssessmentStyle.MIXED,
            passing_score=0.7,
        ),
    )

    gen_pipeline = CourseGenerationPipeline(ckb=ckb)
    return gen_pipeline.generate_full(config), ckb


@pytest.fixture
def concept_map_result(mock_embeddings):
    return _build_concept_map(mock_embeddings)


class TestConceptMap:

    def test_returns_concept_map_package(self, concept_map_result):
        result, ckb = concept_map_result
        assert isinstance(result, ConceptMapPackage)
        assert result.output_format == "concept_map"

    def test_nodes_have_required_fields(self, concept_map_result):
        result, ckb = concept_map_result
        assert len(result.nodes) > 0
        for node in result.nodes:
            assert node.entity_id, "Node missing entity_id"
            assert node.canonical_name, "Node missing canonical_name"
            assert node.entity_type, "Node missing entity_type"
            assert 0.0 <= node.importance <= 1.0, f"Invalid importance: {node.importance}"

    def test_edges_from_ckb_relations(self, concept_map_result):
        result, ckb = concept_map_result
        assert len(result.edges) > 0
        for edge in result.edges:
            assert edge.from_entity, "Edge missing from_entity"
            assert edge.to_entity, "Edge missing to_entity"
            assert edge.relation, "Edge missing relation"

    def test_clusters_from_module_clustering(self, concept_map_result):
        result, ckb = concept_map_result
        assert len(result.clusters) > 0
        for cluster in result.clusters:
            assert cluster.name, "Cluster missing name"
            assert len(cluster.entity_ids) > 0, f"Cluster {cluster.name} has no entities"

    def test_full_fixture_concept_map(self, concept_map_result):
        result, ckb = concept_map_result
        assert len(result.nodes) >= 3, (
            f"Expected >=3 nodes from 3 docs, got {len(result.nodes)}"
        )
        # Verify to_dict works
        d = result.to_dict()
        assert isinstance(d, dict)
        assert d["output_format"] == "concept_map"
        assert len(d["nodes"]) == len(result.nodes)
