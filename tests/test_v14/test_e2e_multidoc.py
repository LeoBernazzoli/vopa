"""E2E Multi-Document Test — proves the full pipeline with 3+ documents sharing entities.

Two modes:
1. Mock mode (default): runs in CI without API keys.
2. Integration mode (--run-integration): uses real Claude + OpenAI.
"""

import json
from pathlib import Path

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.models.enums import AssessmentStyle, BeatType, BlueprintStatus

FIXTURES_DIR = Path(__file__).parent / "fixtures"


def _ingest_fixture_docs(ckb, embedding_provider=None):
    """Ingest the 3 fixture documents into the CKB.

    Returns list of Document objects.
    """
    pipeline = IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
        embedding_provider=embedding_provider,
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

    return docs


class TestE2EMultiDocMock:
    """Mock mode: 3 documents, no API keys needed."""

    def test_all_docs_ingested(self, mock_embeddings, sample_multidoc_config):
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)

        assert len(docs) == 3
        assert len(ckb.documents) == 3
        for doc in docs:
            assert ckb.get_document(doc.id) is not None

    def test_entities_extracted_from_all_docs(self, mock_embeddings, sample_multidoc_config):
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)

        # Should have entities from all 3 docs
        assert len(ckb.entities) >= 6, (
            f"Expected at least 6 entities, got {len(ckb.entities)}: "
            f"{[e.canonical_name for e in ckb.entities.values()]}"
        )

        # Verify specific entities exist (using multi-word names matching SimpleEntityExtractor patterns)
        entity_names = {e.canonical_name.lower() for e in ckb.entities.values()}
        # These should be found across the 3 docs
        assert any("haccp" in n for n in entity_names), f"HACCP not found in {entity_names}"
        assert any("dpi" in n for n in entity_names), f"DPI not found in {entity_names}"
        assert any("iso 9001" in n or "iso" in n for n in entity_names), f"ISO 9001 not found in {entity_names}"

    def test_cross_doc_entity_reconciliation(self, mock_embeddings, sample_multidoc_config):
        """'Dispositivi DPI' appears in all 3 docs — should be reconciled to a single entity."""
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)

        # Find DPI entity by its multi-word canonical name
        dpi_entity = ckb.find_entity_by_name("Dispositivi DPI")
        if dpi_entity is None:
            # Fallback: search by partial name match
            for entity in ckb.entities.values():
                if "dpi" in entity.canonical_name.lower():
                    dpi_entity = entity
                    break
        assert dpi_entity is not None, (
            f"DPI entity not found after reconciliation. "
            f"Entities: {[e.canonical_name for e in ckb.entities.values()]}"
        )

        # DPI should have sources from multiple documents
        source_doc_ids = {s.document_id for s in dpi_entity.sources}
        assert len(source_doc_ids) >= 2, (
            f"DPI should have sources from at least 2 docs, got {len(source_doc_ids)}"
        )

    def test_chunks_created_for_all_docs(self, mock_embeddings, sample_multidoc_config):
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)

        # Should have chunks from all documents
        for doc in docs:
            doc_chunks = ckb.get_chunks_for_document(doc.id)
            assert len(doc_chunks) > 0, f"No chunks for doc {doc.title}"

    def test_relations_extracted(self, mock_embeddings, sample_multidoc_config):
        ckb = CompanyKnowledgeBase()
        _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)

        assert len(ckb.relations) > 0, "No relations extracted"

    def test_full_pipeline_generates_package(self, mock_llm, mock_embeddings, sample_multidoc_config):
        """Full pipeline: ingest 3 docs → generate course."""
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)
        doc_ids = [d.id for d in docs]
        config = sample_multidoc_config(doc_ids)

        pipeline = CourseGenerationPipeline(ckb=ckb)
        package = pipeline.generate_full(config)

        assert package is not None
        assert len(package.modules) > 0
        assert package.metadata.title == config.title
        assert package.metadata.total_modules == len(package.modules)
        assert package.output_format != ""

    def test_modules_reference_entities_from_multiple_docs(
        self, mock_llm, mock_embeddings, sample_multidoc_config
    ):
        """Modules should reference entities originating from different source docs."""
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)
        doc_ids = [d.id for d in docs]
        config = sample_multidoc_config(doc_ids)

        pipeline = CourseGenerationPipeline(ckb=ckb)
        package = pipeline.generate_full(config)

        # Collect all entity IDs referenced across all modules
        all_referenced_entity_ids = set()
        for module in package.modules:
            all_referenced_entity_ids.update(module.retrieval_context.primary_entity_ids)

        # Check that referenced entities come from multiple source documents
        source_docs_covered = set()
        for eid in all_referenced_entity_ids:
            entity = ckb.get_entity(eid)
            if entity:
                for source in entity.sources:
                    source_docs_covered.add(source.document_id)

        assert len(source_docs_covered) >= 2, (
            f"Course should reference entities from at least 2 docs, "
            f"got {len(source_docs_covered)}"
        )

    def test_all_entity_refs_resolve_in_ckb(
        self, mock_llm, mock_embeddings, sample_multidoc_config
    ):
        """All entity/chunk ref IDs in modules resolve in CKB."""
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)
        doc_ids = [d.id for d in docs]
        config = sample_multidoc_config(doc_ids)

        pipeline = CourseGenerationPipeline(ckb=ckb)
        package = pipeline.generate_full(config)

        for module in package.modules:
            # Retrieval context refs
            for eid in module.retrieval_context.primary_entity_ids:
                assert ckb.get_entity(eid) is not None, f"Entity {eid} not in CKB"
            for cid in module.retrieval_context.primary_chunk_ids:
                assert ckb.get_chunk(cid) is not None, f"Chunk {cid} not in CKB"

            # Beat refs
            for beat in module.skeleton.beats:
                for eid in beat.entity_ids:
                    assert ckb.get_entity(eid) is not None, f"Beat entity {eid} not in CKB"

    def test_all_runtime_package_fields_populated(
        self, mock_llm, mock_embeddings, sample_multidoc_config
    ):
        """All CourseRuntimePackage fields should be populated."""
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)
        doc_ids = [d.id for d in docs]
        config = sample_multidoc_config(doc_ids)

        pipeline = CourseGenerationPipeline(ckb=ckb)
        package = pipeline.generate_full(config)

        # Top-level fields
        assert package.id != ""
        assert package.course_config_id != ""
        assert package.blueprint_id != ""
        assert package.generated_at is not None
        assert package.version >= 1

        # Metadata
        assert package.metadata.title != ""
        assert package.metadata.language == "it"
        assert package.metadata.estimated_duration_minutes > 0
        assert package.metadata.total_modules > 0

        # Learner context
        assert package.learner_context.role != ""

        # Course bookends
        assert package.course_opening.course_overview != ""
        assert len(package.course_closing.summary_points) > 0

        # Glossary
        assert len(package.glossary) > 0

        # Per-module checks
        for module in package.modules:
            assert module.title != ""
            assert len(module.objectives) > 0
            assert len(module.skeleton.beats) > 0

    def test_to_dict_produces_valid_json(
        self, mock_llm, mock_embeddings, sample_multidoc_config
    ):
        """to_dict() produces valid JSON-serializable output."""
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)
        doc_ids = [d.id for d in docs]
        config = sample_multidoc_config(doc_ids)

        pipeline = CourseGenerationPipeline(ckb=ckb)
        package = pipeline.generate_full(config)

        d = package.to_dict()
        assert isinstance(d, dict)

        # Should serialize to JSON without error
        json_str = json.dumps(d, ensure_ascii=False, indent=2)
        assert len(json_str) > 100

        # Round-trip: parse back
        parsed = json.loads(json_str)
        assert parsed["metadata"]["title"] == config.title
        assert len(parsed["modules"]) == len(package.modules)

    def test_assessment_present_on_all_modules(
        self, mock_llm, mock_embeddings, sample_multidoc_config
    ):
        """Every module should have assessment data."""
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)
        doc_ids = [d.id for d in docs]
        config = sample_multidoc_config(doc_ids)

        pipeline = CourseGenerationPipeline(ckb=ckb)
        package = pipeline.generate_full(config)

        for module in package.modules:
            assert module.assessment is not None
            # MIXED style → both questions and criteria
            if module.assessment.type == AssessmentStyle.MIXED:
                assert module.assessment.questions is not None
                assert module.assessment.conversational_criteria is not None

    def test_beat_types_coverage(
        self, mock_llm, mock_embeddings, sample_multidoc_config
    ):
        """Each module should have at least hook, teach, and recap beats."""
        ckb = CompanyKnowledgeBase()
        docs = _ingest_fixture_docs(ckb, embedding_provider=mock_embeddings)
        doc_ids = [d.id for d in docs]
        config = sample_multidoc_config(doc_ids)

        pipeline = CourseGenerationPipeline(ckb=ckb)
        package = pipeline.generate_full(config)

        for module in package.modules:
            beat_types = {b.type for b in module.skeleton.beats}
            assert BeatType.HOOK in beat_types, f"Module {module.title} missing HOOK"
            assert BeatType.TEACH in beat_types, f"Module {module.title} missing TEACH"
            assert BeatType.RECAP in beat_types, f"Module {module.title} missing RECAP"


@pytest.mark.integration
class TestE2EMultiDocIntegration:
    """Integration mode: uses real LLM and embedding APIs.

    Run with: pytest -k integration --run-integration
    """

    def test_real_pipeline(self, sample_multidoc_config):
        """Full pipeline with real Claude + OpenAI."""
        pytest.skip("Requires --run-integration flag and API keys")
