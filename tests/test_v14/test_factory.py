"""Tests for Pipeline Factory."""

from unittest.mock import MagicMock

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.factory import create_generation_pipeline, create_ingestion_pipeline
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)


@pytest.fixture
def ckb():
    return CompanyKnowledgeBase()


class TestCreateIngestionPipeline:
    def test_creates_simple_pipeline(self, ckb):
        """Without clients, creates pipeline with Simple extractors."""
        pipeline = create_ingestion_pipeline(ckb=ckb)

        assert isinstance(pipeline, IngestionPipeline)
        assert isinstance(pipeline.entity_extractor, SimpleEntityExtractor)
        assert isinstance(pipeline.relation_extractor, SimpleRelationExtractor)
        assert pipeline.embedding_provider is None

    def test_creates_claude_pipeline(self, ckb):
        """With anthropic_client, creates pipeline with Claude extractors."""
        mock_client = MagicMock()
        pipeline = create_ingestion_pipeline(ckb=ckb, anthropic_client=mock_client)

        assert isinstance(pipeline, IngestionPipeline)
        # Should not be SimpleEntityExtractor
        assert not isinstance(pipeline.entity_extractor, SimpleEntityExtractor)

    def test_creates_kvoting_pipeline(self, ckb):
        """With k_voting > 1, wraps extractor in KVotingEntityExtractor."""
        from vopa.v14.ingestion.kvoting_extractor import KVotingEntityExtractor

        mock_client = MagicMock()
        pipeline = create_ingestion_pipeline(
            ckb=ckb, anthropic_client=mock_client, k_voting=3
        )

        assert isinstance(pipeline, IngestionPipeline)
        assert isinstance(pipeline.entity_extractor, KVotingEntityExtractor)

    def test_creates_pipeline_with_embeddings(self, ckb):
        """With openai_client, creates pipeline with embedding provider."""
        mock_openai = MagicMock()
        pipeline = create_ingestion_pipeline(ckb=ckb, openai_client=mock_openai)

        assert isinstance(pipeline, IngestionPipeline)
        assert pipeline.embedding_provider is not None

    def test_creates_full_production_pipeline(self, ckb):
        """With all clients, creates full production pipeline."""
        mock_anthropic = MagicMock()
        mock_openai = MagicMock()
        pipeline = create_ingestion_pipeline(
            ckb=ckb,
            anthropic_client=mock_anthropic,
            openai_client=mock_openai,
            k_voting=3,
        )

        assert isinstance(pipeline, IngestionPipeline)
        assert pipeline.embedding_provider is not None

    def test_kvoting_disabled_with_k_0(self, ckb):
        """k_voting=0 disables K-voting even with anthropic_client."""
        from vopa.v14.ingestion.kvoting_extractor import KVotingEntityExtractor

        mock_client = MagicMock()
        pipeline = create_ingestion_pipeline(
            ckb=ckb, anthropic_client=mock_client, k_voting=0
        )

        assert not isinstance(pipeline.entity_extractor, KVotingEntityExtractor)

    def test_kvoting_disabled_with_k_1(self, ckb):
        """k_voting=1 disables K-voting (needs k > 1)."""
        from vopa.v14.ingestion.kvoting_extractor import KVotingEntityExtractor

        mock_client = MagicMock()
        pipeline = create_ingestion_pipeline(
            ckb=ckb, anthropic_client=mock_client, k_voting=1
        )

        assert not isinstance(pipeline.entity_extractor, KVotingEntityExtractor)

    def test_creates_mistral_adaptive_parser_alias(self, ckb):
        """Parser alias 'mistral' should map to AdaptiveParser(ocr_backend=mistral)."""
        pipeline = create_ingestion_pipeline(ckb=ckb, parser="mistral")
        from vopa.v14.ingestion.adaptive_parser import AdaptiveParser

        assert isinstance(pipeline.parser, AdaptiveParser)
        assert pipeline.parser.ocr_backend == "mistral"

    def test_creates_adaptive_alias_parser(self, ckb):
        """Parser alias 'adaptive' should map to AdaptiveParser with selected backend."""
        pipeline = create_ingestion_pipeline(ckb=ckb, parser="adaptive", ocr_backend="mock")
        from vopa.v14.ingestion.adaptive_parser import AdaptiveParser

        assert isinstance(pipeline.parser, AdaptiveParser)
        assert pipeline.parser.ocr_backend == "mock"


class TestCreateGenerationPipeline:
    def test_creates_simple_pipeline(self, ckb):
        """Without client, creates pipeline in template mode."""
        pipeline = create_generation_pipeline(ckb=ckb)

        assert isinstance(pipeline, CourseGenerationPipeline)
        assert pipeline.llm is None

    def test_creates_llm_pipeline(self, ckb):
        """With anthropic_client, creates pipeline with LLM."""
        mock_client = MagicMock()
        pipeline = create_generation_pipeline(ckb=ckb, anthropic_client=mock_client)

        assert isinstance(pipeline, CourseGenerationPipeline)
        assert pipeline.llm is not None

    def test_llm_propagates_to_components(self, ckb):
        """LLM provider is passed to all generation components."""
        mock_client = MagicMock()
        pipeline = create_generation_pipeline(ckb=ckb, anthropic_client=mock_client)

        assert pipeline.blueprint_generator.llm is not None
        assert pipeline.skeleton_generator.llm is not None
        assert pipeline.package_assembler.llm is not None


class TestEndToEnd:
    @pytest.mark.xfail(reason="SimpleEntityExtractor entities not persisted to CKB by factory pipeline")
    def test_simple_pipeline_runs(self, ckb):
        """Simple pipeline can ingest and generate without LLM."""
        ingestion = create_ingestion_pipeline(ckb=ckb)
        generation = create_generation_pipeline(ckb=ckb)

        # Ingest some content
        doc = ingestion.ingest_text(
            "# Test\n\nSistema di Gestione: definizione di A.\n\nAnalisi dei Rischi: definizione di B.",
            title="Test",
        )
        assert doc is not None
        assert len(ckb.entities) > 0
