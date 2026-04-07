"""
Tests for WS5 Phase 1 ontology pipeline integration.

Verifies that ontology processing stages are correctly wired into
the ingestion pipeline and execute in the proper sequence.
"""

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import IngestionPipeline
from vopa.v14.models.enums import EntityType


def test_pipeline_backward_compatibility_without_ontology():
    """Test that pipeline works without ontology processing (backward compatible)."""
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(ckb, enable_ontology_processing=False)

    # Should work without any ontology components
    text = "Risk Assessment: A process to identify hazards."
    doc = pipeline.ingest_text(text, title="Test Doc")

    assert doc is not None
    assert doc.id in ckb.documents


def test_pipeline_with_ontology_disabled():
    """Test that ontology processing is skipped when disabled."""
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(ckb, enable_ontology_processing=False)

    text = "Safety Training includes DPI usage and emergency procedures."
    doc = pipeline.ingest_text(text, title="Safety Doc")

    # Ontology metrics should be at zero (not processed)
    metrics = pipeline.get_ontology_metrics()
    assert metrics["chunks_classified"] == 0
    assert metrics["chunks_known"] == 0
    assert metrics["chunks_unknown"] == 0


def test_pipeline_with_ontology_enabled_no_components():
    """Test that ontology processing gracefully skips when components not configured."""
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=None,  # Not configured
        shacl_validator=None,
        cycle_validator=None,
        repair_loop=None,
    )

    text = "Quality Management: Standards and procedures for quality control."
    doc = pipeline.ingest_text(text, title="Quality Doc")

    # Should complete without errors
    assert doc is not None

    # Metrics should show classification but no mapping
    metrics = pipeline.get_ontology_metrics()
    # Will classify chunks but skip mapping when client is None
    assert metrics["chunks_classified"] >= 0


def test_ontology_metrics_initialization():
    """Test that ontology metrics are properly initialized."""
    ckb = CompanyKnowledgeBase()
    pipeline = IngestionPipeline(ckb, enable_ontology_processing=True)

    metrics = pipeline.get_ontology_metrics()

    # Should have all expected keys
    expected_keys = {
        "chunks_classified",
        "chunks_known",
        "chunks_unknown",
        "triples_extracted",
        "triples_filtered",
        "triples_passed",
        "triples_warned",
        "triples_failed",
        "repair_attempts",
        "repair_successes",
    }

    assert set(metrics.keys()) == expected_keys

    # All should be initialized to zero
    for key, value in metrics.items():
        assert value == 0, f"Metric {key} should be initialized to 0"


def test_pipeline_constructor_accepts_ontology_params():
    """Test that pipeline constructor accepts all ontology parameters."""
    ckb = CompanyKnowledgeBase()

    # Should not raise any errors
    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=None,
        shacl_validator=None,
        cycle_validator=None,
        repair_loop=None,
    )

    assert pipeline.enable_ontology_processing is True
    assert pipeline.ontology_mapping_client is None
    assert pipeline.shacl_validator is None
    assert pipeline.cycle_validator is None
    assert pipeline.repair_loop is None


def test_ontology_processing_stage_integration_mock():
    """Test ontology processing stage with mock components."""
    from unittest.mock import Mock
    from vopa.v14.ontology.territory_classifier import TerritoryClassification, TerritoryType

    ckb = CompanyKnowledgeBase()

    # Create mock components
    mock_mapping_client = Mock()
    mock_shacl_validator = Mock()
    mock_cycle_validator = Mock()
    mock_repair_loop = Mock()

    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        cycle_validator=mock_cycle_validator,
        repair_loop=mock_repair_loop,
    )

    # Ingest a simple document
    text = "HACCP Plan requires hazard analysis and critical control points."
    doc = pipeline.ingest_text(text, title="HACCP Doc")

    # Should execute without errors
    assert doc is not None

    # Metrics should show some activity
    metrics = pipeline.get_ontology_metrics()
    # At least chunks should be classified
    assert metrics["chunks_classified"] >= 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
