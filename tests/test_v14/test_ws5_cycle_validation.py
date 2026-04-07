"""
Tests for cycle detection in ontology relations.
"""

import pytest

from vopa.v14.ontology.cycle_validator import CycleValidator, CycleValidationResult


class TestCycleValidator:
    """Test cycle detection for prerequisiteOf and partOf relations."""

    def test_no_cycles_empty(self):
        """Empty relation set has no cycles."""
        validator = CycleValidator()
        result = validator.validate_prerequisite_cycles([])

        assert not result.has_cycles
        assert len(result.cycles) == 0
        assert result.relation_type == "prerequisiteOf"

    def test_no_cycles_linear_chain(self):
        """Linear chain A -> B -> C has no cycles."""
        validator = CycleValidator()
        relations = [
            ("A", "B"),
            ("B", "C"),
        ]
        result = validator.validate_prerequisite_cycles(relations)

        assert not result.has_cycles
        assert len(result.cycles) == 0

    def test_simple_cycle_two_nodes(self):
        """Detect simple cycle A -> B -> A."""
        validator = CycleValidator()
        relations = [
            ("A", "B"),
            ("B", "A"),
        ]
        result = validator.validate_prerequisite_cycles(relations)

        assert result.has_cycles
        assert len(result.cycles) == 1
        # Cycle should contain both A and B
        cycle = result.cycles[0]
        assert set(cycle) == {"A", "B"}

    def test_simple_cycle_three_nodes(self):
        """Detect cycle A -> B -> C -> A."""
        validator = CycleValidator()
        relations = [
            ("A", "B"),
            ("B", "C"),
            ("C", "A"),
        ]
        result = validator.validate_prerequisite_cycles(relations)

        assert result.has_cycles
        assert len(result.cycles) == 1
        cycle = result.cycles[0]
        assert set(cycle) == {"A", "B", "C"}

    def test_self_loop(self):
        """Detect self-loop A -> A."""
        validator = CycleValidator()
        relations = [("A", "A")]
        result = validator.validate_prerequisite_cycles(relations)

        assert result.has_cycles
        assert len(result.cycles) == 1
        assert "A" in result.cycles[0]

    def test_multiple_independent_cycles(self):
        """Detect multiple independent cycles."""
        validator = CycleValidator()
        relations = [
            # Cycle 1: A -> B -> A
            ("A", "B"),
            ("B", "A"),
            # Cycle 2: C -> D -> E -> C
            ("C", "D"),
            ("D", "E"),
            ("E", "C"),
        ]
        result = validator.validate_prerequisite_cycles(relations)

        assert result.has_cycles
        assert len(result.cycles) == 2

    def test_cycle_with_branch(self):
        """Detect cycle in graph with branches."""
        validator = CycleValidator()
        relations = [
            ("A", "B"),
            ("B", "C"),
            ("C", "D"),
            ("D", "B"),  # Cycle: B -> C -> D -> B
            ("D", "E"),  # Branch off
        ]
        result = validator.validate_prerequisite_cycles(relations)

        assert result.has_cycles
        assert len(result.cycles) >= 1
        # Should detect cycle containing B, C, D
        cycle_nodes = set()
        for cycle in result.cycles:
            cycle_nodes.update(cycle)
        assert {"B", "C", "D"}.issubset(cycle_nodes)

    def test_part_of_cycles(self):
        """Detect cycles in partOf relations."""
        validator = CycleValidator()
        relations = [
            ("Section1", "Module1"),
            ("Module1", "Section1"),
        ]
        result = validator.validate_part_of_cycles(relations)

        assert result.has_cycles
        assert result.relation_type == "partOf"
        assert len(result.cycles) == 1

    def test_dag_no_cycles(self):
        """Complex DAG structure with no cycles."""
        validator = CycleValidator()
        relations = [
            ("A", "C"),
            ("A", "D"),
            ("B", "C"),
            ("B", "D"),
            ("C", "E"),
            ("D", "E"),
        ]
        result = validator.validate_prerequisite_cycles(relations)

        assert not result.has_cycles
        assert len(result.cycles) == 0

    def test_result_string_representation(self):
        """Test string representation of results."""
        validator = CycleValidator()

        # No cycles case
        result = validator.validate_prerequisite_cycles([])
        assert "No cycles" in str(result)

        # With cycles case
        result = validator.validate_prerequisite_cycles([("A", "B"), ("B", "A")])
        result_str = str(result)
        assert "cycle" in result_str.lower()
        assert "prerequisiteOf" in result_str
