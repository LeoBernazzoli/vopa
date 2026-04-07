"""Unit tests for WS5 SHACL repair loop.

Tests:
1. Repair loop with valid graph (no repairs needed)
2. Repair loop with violations (successful repair)
3. Repair loop failure after max attempts
4. Repair metrics tracking
5. Integration with SHACL validator
"""

import pytest
from unittest.mock import Mock, MagicMock
from rdflib import Graph

from vopa.v14.ontology.repair_loop import (
    SHACLRepairLoop,
    RepairResult,
    MAX_REPAIR_ATTEMPTS,
)
from vopa.v14.ontology.shacl_validator import ValidationResult
from vopa.v14.ontology.schema import OntologyTriple, EvidenceSpan, OntologyClass, OntologyPredicate


def create_test_triple() -> OntologyTriple:
    """Helper to create a test triple."""
    evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=10,
        end_offset=50,
        text_snippet="test snippet",
    )

    return OntologyTriple(
        subject="test_subject",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.HAS_DOMAIN,
        object="test_object",
        object_class=OntologyClass.CONCEPT,
        confidence=0.85,
        evidence_span=evidence,
    )


def test_repair_loop_already_valid():
    """Test repair loop when graph already conforms (no repair needed)."""
    # Mock SHACL validator
    mock_validator = Mock()
    mock_validator.validate.return_value = ValidationResult(
        conforms=True,
        violations=[],
        warnings=[],
        validation_text="Graph conforms",
    )

    # Mock prompt manager
    mock_pm = Mock()

    repair_loop = SHACLRepairLoop(
        llm=None, prompt_manager=mock_pm, shacl_validator=mock_validator
    )

    triples = [create_test_triple()]
    data_graph = Graph()

    result = repair_loop.repair_and_validate(triples, data_graph)

    assert result.metrics.final_result == RepairResult.SUCCESS
    assert result.metrics.repair_attempts == 0
    assert result.metrics.initial_violations == 0
    assert result.metrics.final_violations == 0
    assert len(result.triples) == 1
    assert mock_validator.validate.call_count == 1  # Only initial validation


def test_repair_loop_successful_repair():
    """Test repair loop with violations that get fixed."""
    # Mock SHACL validator
    mock_validator = Mock()

    # First call: violations present
    # Second call: violations fixed
    mock_validator.validate.side_effect = [
        ValidationResult(
            conforms=False,
            violations=[{"message": "Test violation"}],
            warnings=[],
            validation_text="Validation failed",
        ),
        ValidationResult(
            conforms=True,
            violations=[],
            warnings=[],
            validation_text="Graph conforms",
        ),
    ]

    mock_pm = Mock()

    repair_loop = SHACLRepairLoop(
        llm=None, prompt_manager=mock_pm, shacl_validator=mock_validator
    )

    triples = [create_test_triple()]
    data_graph = Graph()

    result = repair_loop.repair_and_validate(triples, data_graph)

    assert result.metrics.final_result == RepairResult.SUCCESS
    assert result.metrics.repair_attempts == 1
    assert result.metrics.initial_violations == 1
    assert result.metrics.final_violations == 0
    assert mock_validator.validate.call_count == 2  # Initial + 1 retry


def test_repair_loop_failure_after_max_attempts():
    """Test repair loop failure after MAX_REPAIR_ATTEMPTS."""
    # Mock SHACL validator - always returns violations
    mock_validator = Mock()
    mock_validator.validate.return_value = ValidationResult(
        conforms=False,
        violations=[{"message": "Persistent violation"}],
        warnings=[],
        validation_text="Validation failed",
    )

    mock_pm = Mock()

    repair_loop = SHACLRepairLoop(
        llm=None, prompt_manager=mock_pm, shacl_validator=mock_validator
    )

    triples = [create_test_triple()]
    data_graph = Graph()

    result = repair_loop.repair_and_validate(triples, data_graph)

    assert result.metrics.final_result == RepairResult.FAILURE
    assert result.metrics.repair_attempts == MAX_REPAIR_ATTEMPTS
    assert result.metrics.initial_violations == 1
    assert result.metrics.final_violations == 1
    # Initial validation + MAX_REPAIR_ATTEMPTS retries
    assert mock_validator.validate.call_count == 1 + MAX_REPAIR_ATTEMPTS


def test_repair_loop_with_warnings():
    """Test repair loop with warnings (non-blocking)."""
    # Mock SHACL validator
    mock_validator = Mock()
    mock_validator.validate.return_value = ValidationResult(
        conforms=True,  # Conforms despite warnings
        violations=[],
        warnings=[{"message": "Test warning"}],
        validation_text="Graph conforms with warnings",
    )

    mock_pm = Mock()

    repair_loop = SHACLRepairLoop(
        llm=None, prompt_manager=mock_pm, shacl_validator=mock_validator
    )

    triples = [create_test_triple()]
    data_graph = Graph()

    result = repair_loop.repair_and_validate(triples, data_graph)

    assert result.metrics.final_result == RepairResult.SUCCESS
    assert result.metrics.repair_attempts == 0  # No repair needed for warnings
    assert result.metrics.final_violations == 0
    assert result.metrics.final_warnings == 1


def test_repair_metrics_tracking():
    """Test that repair metrics are correctly tracked."""
    mock_validator = Mock()

    # Simulate progressive repair
    mock_validator.validate.side_effect = [
        ValidationResult(
            conforms=False,
            violations=[{"msg": "v1"}, {"msg": "v2"}, {"msg": "v3"}],
            warnings=[{"msg": "w1"}],
            validation_text="3 violations, 1 warning",
        ),
        ValidationResult(
            conforms=False,
            violations=[{"msg": "v1"}],
            warnings=[{"msg": "w1"}, {"msg": "w2"}],
            validation_text="1 violation, 2 warnings",
        ),
        ValidationResult(
            conforms=True,
            violations=[],
            warnings=[{"msg": "w1"}, {"msg": "w2"}],
            validation_text="0 violations, 2 warnings",
        ),
    ]

    mock_pm = Mock()

    repair_loop = SHACLRepairLoop(
        llm=None, prompt_manager=mock_pm, shacl_validator=mock_validator
    )

    triples = [create_test_triple()]
    data_graph = Graph()

    result = repair_loop.repair_and_validate(triples, data_graph)

    assert result.metrics.final_result == RepairResult.SUCCESS
    assert result.metrics.repair_attempts == 2
    assert result.metrics.initial_violations == 3
    assert result.metrics.final_violations == 0
    assert result.metrics.initial_warnings == 1
    assert result.metrics.final_warnings == 2
    assert len(result.metrics.repairs_applied) > 0


def test_repair_loop_custom_max_attempts():
    """Test repair loop with custom max attempts."""
    mock_validator = Mock()
    mock_validator.validate.return_value = ValidationResult(
        conforms=False,
        violations=[{"message": "Persistent violation"}],
        warnings=[],
        validation_text="Validation failed",
    )

    mock_pm = Mock()

    custom_max = 5
    repair_loop = SHACLRepairLoop(
        llm=None,
        prompt_manager=mock_pm,
        shacl_validator=mock_validator,
        max_attempts=custom_max,
    )

    triples = [create_test_triple()]
    data_graph = Graph()

    result = repair_loop.repair_and_validate(triples, data_graph)

    assert result.metrics.final_result == RepairResult.FAILURE
    assert result.metrics.repair_attempts == custom_max
    assert mock_validator.validate.call_count == 1 + custom_max


def test_repair_loop_multiple_triples():
    """Test repair loop with multiple triples."""
    mock_validator = Mock()
    mock_validator.validate.side_effect = [
        ValidationResult(
            conforms=False,
            violations=[{"message": "Test violation"}],
            warnings=[],
            validation_text="Validation failed",
        ),
        ValidationResult(
            conforms=True,
            violations=[],
            warnings=[],
            validation_text="Graph conforms",
        ),
    ]

    mock_pm = Mock()

    repair_loop = SHACLRepairLoop(
        llm=None, prompt_manager=mock_pm, shacl_validator=mock_validator
    )

    triples = [create_test_triple(), create_test_triple(), create_test_triple()]
    data_graph = Graph()

    result = repair_loop.repair_and_validate(triples, data_graph)

    assert result.metrics.final_result == RepairResult.SUCCESS
    assert len(result.triples) == 3
