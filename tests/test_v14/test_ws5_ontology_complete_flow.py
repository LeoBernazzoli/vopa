"""
Test complete ontology processing flow in pipeline.

Verifies the full WS5 Wave 1 / A3 ontology stage flow:
1. Territory classification (known vs unknown)
2. Mapping LLM call (known only)
3. Schema validation + retries
4. SHACL + cycle validation
5. Repair loop (max 3 attempts)
6. Routing (pass/warn → KG, fail → human queue)
"""

import pytest
from unittest.mock import Mock, MagicMock
from dataclasses import dataclass

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import IngestionPipeline
from vopa.v14.models.enums import EntityType
from vopa.v14.ontology.territory_classifier import TerritoryClassification, TerritoryType
from vopa.v14.ontology.schema import OntologyTriple, EvidenceSpan
from vopa.v14.ontology.constants import OntologyPredicate, OntologyClass
from vopa.v14.ontology.repair_loop import (
    RepairOutput,
    RepairMetrics,
    RepairResult,
    UnifiedValidationResult,
    RoutingTag,
)
from vopa.v14.ontology.shacl_validator import ValidationResult


@dataclass
class MockMappingOutput:
    """Mock output from mapping client."""
    triples: list[OntologyTriple]
    metrics: Mock


def test_ontology_flow_known_chunk_passes():
    """Test ontology flow for known chunk that passes validation."""
    ckb = CompanyKnowledgeBase()

    # Mock territory classifier to return KNOWN
    mock_mapping_client = Mock()
    mock_repair_loop = Mock()

    # Setup mock mapping output
    mock_evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=0,
        end_offset=50,
        text_snippet="Text snippet",
    )
    mock_triple = OntologyTriple(
        subject="entity_1",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.HAS_DOMAIN,
        object="ComplianceTraining",
        object_class=OntologyClass.CONCEPT,
        confidence=0.9,
        evidence_span=mock_evidence,
    )
    mock_mapping_metrics = Mock()
    mock_mapping_metrics.parse_attempts = 1
    mock_mapping_metrics.schema_validation_attempts = 1

    mock_mapping_output = MockMappingOutput(
        triples=[mock_triple],
        metrics=mock_mapping_metrics,
    )
    mock_mapping_client.map_chunk_to_triples.return_value = mock_mapping_output

    # Setup mock repair output (PASS)
    shacl_result = ValidationResult(
        conforms=True,
        violations=[],
        warnings=[],
        validation_text="All checks passed",
    )
    unified_result = UnifiedValidationResult(
        shacl_result=shacl_result,
        cycle_results=[],
        routing_tag=RoutingTag.PASS,
    )
    repair_metrics = RepairMetrics(
        repair_attempts=0,
        final_result=RepairResult.SUCCESS,
        initial_violations=0,
        final_violations=0,
        initial_warnings=0,
        final_warnings=0,
        initial_cycles=0,
        final_cycles=0,
        repairs_applied=[],
        routing_tag=RoutingTag.PASS,
    )
    mock_repair_output = RepairOutput(
        triples=[mock_triple],
        metrics=repair_metrics,
        validation_result=unified_result,
    )
    mock_repair_loop.repair_and_validate.return_value = mock_repair_output

    # Need to provide shacl_validator for the stage to proceed
    mock_shacl_validator = Mock()

    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        repair_loop=mock_repair_loop,
    )

    # Ingest text
    text = "Risk Assessment: Identify hazards and implement safety controls."
    doc = pipeline.ingest_text(text, title="Safety Doc")

    assert doc is not None

    # Verify metrics
    metrics = pipeline.get_ontology_metrics()
    assert metrics["chunks_classified"] >= 1
    assert metrics["chunks_known"] >= 1
    assert metrics["triples_passed"] >= 1
    assert metrics["triples_failed"] == 0


def test_ontology_flow_known_chunk_warns():
    """Test ontology flow for known chunk with warnings."""
    ckb = CompanyKnowledgeBase()

    mock_mapping_client = Mock()
    mock_repair_loop = Mock()

    # Setup mock mapping output
    mock_evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=0,
        end_offset=50,
        text_snippet="Text snippet",
    )
    mock_triple = OntologyTriple(
        subject="entity_1",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.HAS_DOMAIN,
        object="ComplianceTraining",
        object_class=OntologyClass.CONCEPT,
        confidence=0.9,
        evidence_span=mock_evidence,
    )
    mock_mapping_metrics = Mock()
    mock_mapping_metrics.parse_attempts = 1
    mock_mapping_metrics.schema_validation_attempts = 1

    mock_mapping_output = MockMappingOutput(
        triples=[mock_triple],
        metrics=mock_mapping_metrics,
    )
    mock_mapping_client.map_chunk_to_triples.return_value = mock_mapping_output

    # Setup mock repair output (WARN)
    shacl_result = ValidationResult(
        conforms=True,
        violations=[],
        warnings=[{"message": "Minor issue", "severity": "warning"}],
        validation_text="Passed with warnings",
    )
    unified_result = UnifiedValidationResult(
        shacl_result=shacl_result,
        cycle_results=[],
        routing_tag=RoutingTag.WARN,
    )
    repair_metrics = RepairMetrics(
        repair_attempts=0,
        final_result=RepairResult.SUCCESS,
        initial_violations=0,
        final_violations=0,
        initial_warnings=1,
        final_warnings=1,
        initial_cycles=0,
        final_cycles=0,
        repairs_applied=[],
        routing_tag=RoutingTag.WARN,
    )
    mock_repair_output = RepairOutput(
        triples=[mock_triple],
        metrics=repair_metrics,
        validation_result=unified_result,
    )
    mock_repair_loop.repair_and_validate.return_value = mock_repair_output

    # Need to provide shacl_validator for the stage to proceed
    mock_shacl_validator = Mock()

    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        repair_loop=mock_repair_loop,
    )

    text = "Quality Control: Standards and audit procedures."
    doc = pipeline.ingest_text(text, title="Quality Doc")

    assert doc is not None

    # Verify metrics
    metrics = pipeline.get_ontology_metrics()
    assert metrics["chunks_classified"] >= 1
    assert metrics["chunks_known"] >= 1
    assert metrics["triples_warned"] >= 1
    assert metrics["triples_passed"] == 0
    assert metrics["triples_failed"] == 0


def test_ontology_flow_known_chunk_fails():
    """Test ontology flow for known chunk that fails validation."""
    ckb = CompanyKnowledgeBase()

    mock_mapping_client = Mock()
    mock_repair_loop = Mock()

    # Setup mock mapping output
    mock_evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=0,
        end_offset=50,
        text_snippet="Text snippet",
    )
    mock_triple = OntologyTriple(
        subject="entity_1",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.HAS_DOMAIN,
        object="ComplianceTraining",
        object_class=OntologyClass.CONCEPT,
        confidence=0.9,
        evidence_span=mock_evidence,
    )
    mock_mapping_metrics = Mock()
    mock_mapping_metrics.parse_attempts = 1
    mock_mapping_metrics.schema_validation_attempts = 1

    mock_mapping_output = MockMappingOutput(
        triples=[mock_triple],
        metrics=mock_mapping_metrics,
    )
    mock_mapping_client.map_chunk_to_triples.return_value = mock_mapping_output

    # Setup mock repair output (FAIL after attempts)
    shacl_result = ValidationResult(
        conforms=False,
        violations=[{"message": "Domain mismatch", "severity": "violation"}],
        warnings=[],
        validation_text="Validation failed",
    )
    unified_result = UnifiedValidationResult(
        shacl_result=shacl_result,
        cycle_results=[],
        routing_tag=RoutingTag.HUMAN_QUEUE,
    )
    repair_metrics = RepairMetrics(
        repair_attempts=3,
        final_result=RepairResult.FAILURE,
        initial_violations=1,
        final_violations=1,
        initial_warnings=0,
        final_warnings=0,
        initial_cycles=0,
        final_cycles=0,
        repairs_applied=["attempt_1", "attempt_2", "attempt_3"],
        routing_tag=RoutingTag.HUMAN_QUEUE,
    )
    mock_repair_output = RepairOutput(
        triples=[mock_triple],
        metrics=repair_metrics,
        validation_result=unified_result,
    )
    mock_repair_loop.repair_and_validate.return_value = mock_repair_output

    # Need to provide shacl_validator for the stage to proceed
    mock_shacl_validator = Mock()

    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        repair_loop=mock_repair_loop,
    )

    text = "Emergency Response: Critical procedures for incident management."
    doc = pipeline.ingest_text(text, title="Emergency Doc")

    assert doc is not None

    # Verify metrics
    metrics = pipeline.get_ontology_metrics()
    assert metrics["chunks_classified"] >= 1
    assert metrics["chunks_known"] >= 1
    assert metrics["triples_failed"] >= 1
    assert metrics["triples_passed"] == 0
    assert metrics["repair_attempts"] >= 3


def test_ontology_flow_unknown_chunk_skipped():
    """Test that unknown chunks are logged but not processed."""
    ckb = CompanyKnowledgeBase()

    mock_mapping_client = Mock()
    mock_repair_loop = Mock()

    # Need to provide shacl_validator for the stage to proceed
    mock_shacl_validator = Mock()

    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        repair_loop=mock_repair_loop,
    )

    # Text with no recognizable entities (will be classified as unknown)
    text = "This is random text with no entities."
    doc = pipeline.ingest_text(text, title="Random Doc")

    assert doc is not None

    # Verify metrics - should have unknown chunks
    metrics = pipeline.get_ontology_metrics()
    assert metrics["chunks_classified"] >= 1
    # Unknown chunks should not trigger mapping
    assert metrics["triples_extracted"] == 0


def test_ontology_flow_mapping_failure():
    """Test handling of mapping client failures."""
    ckb = CompanyKnowledgeBase()

    # Mock mapping client that returns None (failure after retries)
    mock_mapping_client = Mock()
    mock_mapping_client.map_chunk_to_triples.return_value = None

    mock_repair_loop = Mock()

    # Need to provide shacl_validator for the stage to proceed
    mock_shacl_validator = Mock()

    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        repair_loop=mock_repair_loop,
    )

    text = "Safety Training: Procedures and protocols."
    doc = pipeline.ingest_text(text, title="Safety Doc")

    assert doc is not None

    # Verify metrics - mapping failures should be tracked
    metrics = pipeline.get_ontology_metrics()
    assert metrics["chunks_classified"] >= 1
    # Mapping failures should not crash pipeline
    assert metrics["triples_extracted"] == 0


def test_ontology_flow_with_repair_success():
    """Test ontology flow with successful repair."""
    ckb = CompanyKnowledgeBase()

    mock_mapping_client = Mock()
    mock_repair_loop = Mock()

    # Setup mock mapping output
    mock_evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=0,
        end_offset=50,
        text_snippet="Text snippet",
    )
    mock_triple = OntologyTriple(
        subject="entity_1",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.HAS_DOMAIN,
        object="ComplianceTraining",
        object_class=OntologyClass.CONCEPT,
        confidence=0.9,
        evidence_span=mock_evidence,
    )
    mock_mapping_metrics = Mock()
    mock_mapping_metrics.parse_attempts = 1
    mock_mapping_metrics.schema_validation_attempts = 1

    mock_mapping_output = MockMappingOutput(
        triples=[mock_triple],
        metrics=mock_mapping_metrics,
    )
    mock_mapping_client.map_chunk_to_triples.return_value = mock_mapping_output

    # Setup mock repair output (SUCCESS after 2 attempts)
    shacl_result = ValidationResult(
        conforms=True,
        violations=[],
        warnings=[],
        validation_text="All checks passed after repair",
    )
    unified_result = UnifiedValidationResult(
        shacl_result=shacl_result,
        cycle_results=[],
        routing_tag=RoutingTag.PASS,
    )
    repair_metrics = RepairMetrics(
        repair_attempts=2,
        final_result=RepairResult.SUCCESS,
        initial_violations=1,
        final_violations=0,
        initial_warnings=0,
        final_warnings=0,
        initial_cycles=0,
        final_cycles=0,
        repairs_applied=["fix_domain", "fix_range"],
        routing_tag=RoutingTag.PASS,
    )
    mock_repair_output = RepairOutput(
        triples=[mock_triple],
        metrics=repair_metrics,
        validation_result=unified_result,
    )
    mock_repair_loop.repair_and_validate.return_value = mock_repair_output

    # Need to provide shacl_validator for the stage to proceed
    mock_shacl_validator = Mock()

    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        repair_loop=mock_repair_loop,
    )

    text = "Training Module: Employee safety and compliance."
    doc = pipeline.ingest_text(text, title="Training Doc")

    assert doc is not None

    # Verify metrics
    metrics = pipeline.get_ontology_metrics()
    assert metrics["chunks_classified"] >= 1
    assert metrics["chunks_known"] >= 1
    assert metrics["triples_passed"] >= 1
    assert metrics["repair_attempts"] >= 2
    assert metrics["repair_successes"] >= 1


def test_ontology_flow_error_handling():
    """Test error handling in ontology processing."""
    ckb = CompanyKnowledgeBase()

    # Mock mapping client that raises exception
    mock_mapping_client = Mock()
    mock_mapping_client.map_chunk_to_triples.side_effect = Exception("LLM timeout")

    mock_repair_loop = Mock()

    # Need to provide shacl_validator for the stage to proceed
    mock_shacl_validator = Mock()

    pipeline = IngestionPipeline(
        ckb,
        enable_ontology_processing=True,
        ontology_mapping_client=mock_mapping_client,
        shacl_validator=mock_shacl_validator,
        repair_loop=mock_repair_loop,
    )

    text = "Quality Standards: ISO compliance requirements."
    doc = pipeline.ingest_text(text, title="Quality Doc")

    # Should complete without crashing
    assert doc is not None

    # Verify error handling
    metrics = pipeline.get_ontology_metrics()
    assert metrics["chunks_classified"] >= 1
    # Exception should be caught and logged


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
