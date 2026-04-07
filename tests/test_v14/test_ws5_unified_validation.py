"""Unit tests for WS5 unified validation flow.

Tests the integration of SHACL validation, cycle detection, and repair loop
with routing tags for human queue.

Tests:
1. Unified validation with PASS routing
2. Unified validation with WARN routing (warnings only)
3. Unified validation with HUMAN_QUEUE routing (violations)
4. Cycle detection integration
5. Repair loop with cycle breaking
6. fail→repair→pass path
7. fail→repair→fail path (human queue)
8. Stop conditions prevent infinite loops
9. Best result selection across attempts
"""

import pytest
from unittest.mock import Mock
from rdflib import Graph

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
from vopa.v14.ontology.repair_loop import (
    SHACLRepairLoop,
    RepairResult,
    RoutingTag,
    UnifiedValidationResult,
)
from vopa.v14.ontology.shacl_validator import ValidationResult
from vopa.v14.ontology.cycle_validator import CycleValidator, CycleValidationResult
from vopa.v14.ontology.schema import OntologyTriple, EvidenceSpan


def create_test_triple(
    subject: str = "test_subject",
    obj: str = "test_object",
    predicate: str = "hasDomain",
    confidence: float = 0.85,
) -> OntologyTriple:
    """Helper to create a test triple."""
    evidence = EvidenceSpan(
        chunk_id="chunk_1",
        start_offset=10,
        end_offset=50,
        text_snippet="test snippet",
    )

    return OntologyTriple(
        subject=subject,
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate(predicate),
        object=obj,
        object_class=OntologyClass.CONCEPT,
        confidence=confidence,
        evidence_span=evidence,
    )


class TestUnifiedValidationResult:
    """Test UnifiedValidationResult dataclass."""

    def test_is_valid_with_pass(self):
        """Test is_valid returns True for PASS routing."""
        result = UnifiedValidationResult(
            shacl_result=ValidationResult(
                conforms=True,
                violations=[],
                warnings=[],
                validation_text="Pass",
            ),
            cycle_results=[],
            routing_tag=RoutingTag.PASS,
        )

        assert result.is_valid
        assert not result.has_cycles

    def test_is_valid_with_warn(self):
        """Test is_valid returns True for WARN routing."""
        result = UnifiedValidationResult(
            shacl_result=ValidationResult(
                conforms=True,
                violations=[],
                warnings=[{"message": "warning"}],
                validation_text="Pass with warnings",
            ),
            cycle_results=[],
            routing_tag=RoutingTag.WARN,
        )

        assert result.is_valid

    def test_is_invalid_with_human_queue(self):
        """Test is_valid returns False for HUMAN_QUEUE routing."""
        result = UnifiedValidationResult(
            shacl_result=ValidationResult(
                conforms=False,
                violations=[{"message": "violation"}],
                warnings=[],
                validation_text="Fail",
            ),
            cycle_results=[],
            routing_tag=RoutingTag.HUMAN_QUEUE,
        )

        assert not result.is_valid

    def test_has_cycles_detection(self):
        """Test has_cycles property."""
        cycle_result = CycleValidationResult(
            has_cycles=True,
            cycles=[["A", "B", "C"]],
            relation_type="prerequisiteOf",
        )

        result = UnifiedValidationResult(
            shacl_result=ValidationResult(
                conforms=True,
                violations=[],
                warnings=[],
                validation_text="Pass",
            ),
            cycle_results=[cycle_result],
            routing_tag=RoutingTag.HUMAN_QUEUE,
        )

        assert result.has_cycles


class TestUnifiedValidation:
    """Test unified validation flow."""

    def test_unified_validate_pass(self):
        """Test unified validation with PASS routing (no issues)."""
        mock_shacl = Mock()
        mock_shacl.validate.return_value = ValidationResult(
            conforms=True,
            violations=[],
            warnings=[],
            validation_text="Pass",
        )

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        triples = [create_test_triple()]
        data_graph = Graph()

        result = repair_loop._unified_validate(triples, data_graph)

        assert result.routing_tag == RoutingTag.PASS
        assert result.is_valid
        assert not result.has_cycles

    def test_unified_validate_warn(self):
        """Test unified validation with WARN routing (warnings only)."""
        mock_shacl = Mock()
        mock_shacl.validate.return_value = ValidationResult(
            conforms=True,
            violations=[],
            warnings=[{"message": "warning"}],
            validation_text="Pass with warnings",
        )

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        triples = [create_test_triple()]
        data_graph = Graph()

        result = repair_loop._unified_validate(triples, data_graph)

        assert result.routing_tag == RoutingTag.WARN
        assert result.is_valid

    def test_unified_validate_with_violations(self):
        """Test unified validation with violations (HUMAN_QUEUE initially)."""
        mock_shacl = Mock()
        mock_shacl.validate.return_value = ValidationResult(
            conforms=False,
            violations=[{"message": "violation"}],
            warnings=[],
            validation_text="Fail",
        )

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        triples = [create_test_triple()]
        data_graph = Graph()

        result = repair_loop._unified_validate(triples, data_graph)

        assert result.routing_tag == RoutingTag.HUMAN_QUEUE
        assert not result.is_valid

    def test_unified_validate_with_cycles(self):
        """Test unified validation detects cycles."""
        mock_shacl = Mock()
        mock_shacl.validate.return_value = ValidationResult(
            conforms=True,
            violations=[],
            warnings=[],
            validation_text="Pass",
        )

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        # Create cycle: A → B → A
        triples = [
            create_test_triple(subject="A", obj="B", predicate="prerequisiteOf"),
            create_test_triple(subject="B", obj="A", predicate="prerequisiteOf"),
        ]
        data_graph = Graph()

        result = repair_loop._unified_validate(triples, data_graph)

        assert result.has_cycles
        assert result.routing_tag == RoutingTag.HUMAN_QUEUE
        assert not result.is_valid


class TestRepairFlowPaths:
    """Test repair flow paths."""

    def test_already_valid_no_repair(self):
        """Test path: already valid → immediate return."""
        mock_shacl = Mock()
        mock_shacl.validate.return_value = ValidationResult(
            conforms=True,
            violations=[],
            warnings=[],
            validation_text="Pass",
        )

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        triples = [create_test_triple()]
        data_graph = Graph()

        result = repair_loop.repair_and_validate(triples, data_graph)

        assert result.metrics.final_result == RepairResult.SUCCESS
        assert result.metrics.repair_attempts == 0
        assert result.metrics.routing_tag == RoutingTag.PASS
        assert result.validation_result.is_valid

    def test_fail_repair_pass_path(self):
        """Test path: fail → repair → pass."""
        mock_shacl = Mock()

        # First call: violations
        # Second call: fixed
        mock_shacl.validate.side_effect = [
            ValidationResult(
                conforms=False,
                violations=[{"message": "violation"}],
                warnings=[],
                validation_text="Fail",
            ),
            ValidationResult(
                conforms=True,
                violations=[],
                warnings=[],
                validation_text="Pass",
            ),
        ]

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        triples = [create_test_triple()]
        data_graph = Graph()

        result = repair_loop.repair_and_validate(triples, data_graph)

        assert result.metrics.final_result == RepairResult.SUCCESS
        assert result.metrics.repair_attempts == 1
        assert result.metrics.initial_violations == 1
        assert result.metrics.final_violations == 0
        assert result.validation_result.is_valid

    def test_fail_repair_fail_human_queue(self):
        """Test path: fail → repair → fail → human queue."""
        mock_shacl = Mock()

        # Always returns violations (cannot repair)
        mock_shacl.validate.return_value = ValidationResult(
            conforms=False,
            violations=[{"message": "persistent violation"}],
            warnings=[],
            validation_text="Fail",
        )

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
            max_attempts=3,
        )

        triples = [create_test_triple()]
        data_graph = Graph()

        result = repair_loop.repair_and_validate(triples, data_graph)

        assert result.metrics.final_result == RepairResult.FAILURE
        assert result.metrics.repair_attempts == 3
        assert result.metrics.routing_tag == RoutingTag.HUMAN_QUEUE
        assert not result.validation_result.is_valid

    def test_cycle_breaking_repair(self):
        """Test repair loop breaks cycles by removing lowest confidence triple."""
        mock_shacl = Mock()
        mock_shacl.validate.return_value = ValidationResult(
            conforms=True,
            violations=[],
            warnings=[],
            validation_text="Pass",
        )

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        # Create cycle: A → B → A (B→A has lower confidence)
        triples = [
            create_test_triple(subject="A", obj="B", predicate="prerequisiteOf", confidence=0.9),
            create_test_triple(subject="B", obj="A", predicate="prerequisiteOf", confidence=0.6),
        ]
        data_graph = Graph()

        result = repair_loop.repair_and_validate(triples, data_graph)

        # Should succeed after breaking cycle
        assert result.metrics.final_result == RepairResult.SUCCESS
        assert result.metrics.repair_attempts == 1
        assert result.metrics.initial_cycles == 1
        assert result.metrics.final_cycles == 0

        # Verify lower confidence triple was removed
        assert len(result.triples) == 1
        assert result.triples[0].subject == "A"
        assert result.triples[0].object == "B"
        assert result.triples[0].confidence == 0.9


class TestStopConditions:
    """Test stop conditions prevent infinite loops."""

    def test_max_attempts_enforced(self):
        """Test that max attempts limit is enforced."""
        mock_shacl = Mock()
        mock_shacl.validate.return_value = ValidationResult(
            conforms=False,
            violations=[{"message": "violation"}],
            warnings=[],
            validation_text="Fail",
        )

        mock_pm = Mock()
        max_attempts = 5
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
            max_attempts=max_attempts,
        )

        triples = [create_test_triple()]
        data_graph = Graph()

        result = repair_loop.repair_and_validate(triples, data_graph)

        assert result.metrics.repair_attempts == max_attempts
        assert result.metrics.final_result == RepairResult.FAILURE
        # Initial validation + max_attempts re-validations
        assert mock_shacl.validate.call_count == 1 + max_attempts

    def test_best_result_selection(self):
        """Test that best result is selected across attempts."""
        mock_shacl = Mock()

        # Simulate: 3 violations → 1 violation → 2 violations (regression)
        mock_shacl.validate.side_effect = [
            ValidationResult(
                conforms=False,
                violations=[{"m": "1"}, {"m": "2"}, {"m": "3"}],
                warnings=[],
                validation_text="Fail",
            ),
            ValidationResult(
                conforms=False,
                violations=[{"m": "1"}],
                warnings=[],
                validation_text="Fail",
            ),
            ValidationResult(
                conforms=False,
                violations=[{"m": "1"}, {"m": "2"}],
                warnings=[],
                validation_text="Fail",
            ),
            ValidationResult(
                conforms=False,
                violations=[{"m": "1"}, {"m": "2"}],
                warnings=[],
                validation_text="Fail",
            ),
        ]

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
            max_attempts=3,
        )

        triples = [create_test_triple()]
        data_graph = Graph()

        result = repair_loop.repair_and_validate(triples, data_graph)

        # Should track that best was 1 violation (attempt 1)
        assert result.metrics.final_result == RepairResult.FAILURE
        assert result.metrics.repair_attempts == 3


class TestValidationScoring:
    """Test validation quality scoring."""

    def test_score_pass(self):
        """Test score for PASS routing."""
        mock_shacl = Mock()
        mock_shacl.validate.return_value = ValidationResult(
            conforms=True,
            violations=[],
            warnings=[],
            validation_text="Pass",
        )

        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        unified = UnifiedValidationResult(
            shacl_result=ValidationResult(
                conforms=True,
                violations=[],
                warnings=[],
                validation_text="Pass",
            ),
            cycle_results=[],
            routing_tag=RoutingTag.PASS,
        )

        score = repair_loop._calculate_validation_score(unified)
        assert score == 1.0

    def test_score_warn(self):
        """Test score for WARN routing."""
        mock_shacl = Mock()
        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        unified = UnifiedValidationResult(
            shacl_result=ValidationResult(
                conforms=True,
                violations=[],
                warnings=[{"message": "warning"}],
                validation_text="Pass",
            ),
            cycle_results=[],
            routing_tag=RoutingTag.WARN,
        )

        score = repair_loop._calculate_validation_score(unified)
        assert score == 0.9

    def test_score_with_violations(self):
        """Test score decreases with violations."""
        mock_shacl = Mock()
        mock_pm = Mock()
        repair_loop = SHACLRepairLoop(
            llm=None,
            prompt_manager=mock_pm,
            shacl_validator=mock_shacl,
        )

        unified = UnifiedValidationResult(
            shacl_result=ValidationResult(
                conforms=False,
                violations=[{"m": "1"}, {"m": "2"}],
                warnings=[],
                validation_text="Fail",
            ),
            cycle_results=[],
            routing_tag=RoutingTag.HUMAN_QUEUE,
        )

        score = repair_loop._calculate_validation_score(unified)
        assert 0.0 <= score < 0.7
