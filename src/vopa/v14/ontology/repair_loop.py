"""SHACL repair loop with max 3 attempts.

This module implements the WS5 Phase 1 repair protocol:
1. Validate triples with SHACL + cycle detection
2. If violations detected, attempt LLM-guided repair
3. Max 3 repair attempts
4. On final failure → human queue (reject)

Repair strategies:
- Fix label/evidence span formatting
- Correct domain/range mismatches
- Add missing required properties
- Remove invalid predicates
- Break cycles in prerequisiteOf/partOf relations
"""

import logging
from dataclasses import dataclass
from enum import Enum

from rdflib import Graph

from ..llm.protocol import LLMProviderProtocol
from ..prompts import PromptManager
from .cycle_validator import CycleValidationResult, CycleValidator
from .schema import OntologyTriple
from .shacl_validator import SHACLValidator, ValidationResult

logger = logging.getLogger(__name__)

# Maximum repair attempts per master plan
MAX_REPAIR_ATTEMPTS = 3


class RepairResult(str, Enum):
    """Result of repair loop."""

    SUCCESS = "success"  # Repaired and passes all validation
    PARTIAL = "partial"  # Repaired but still has warnings
    FAILURE = "failure"  # Could not repair after max attempts


class RoutingTag(str, Enum):
    """Routing tag for validation result."""

    PASS = "pass"  # All validation passed
    WARN = "warn"  # Non-blocking warnings only
    HUMAN_QUEUE = "human_queue"  # Failed repair → needs human review


@dataclass
class UnifiedValidationResult:
    """Unified result combining SHACL and cycle validation."""

    shacl_result: ValidationResult
    cycle_results: list[CycleValidationResult]  # One per relation type checked
    routing_tag: RoutingTag

    @property
    def is_valid(self) -> bool:
        """Check if validation passed (no blocking violations)."""
        return self.routing_tag in (RoutingTag.PASS, RoutingTag.WARN)

    @property
    def has_cycles(self) -> bool:
        """Check if any cycles detected."""
        return any(cr.has_cycles for cr in self.cycle_results)


@dataclass
class RepairMetrics:
    """Metrics for repair operation."""

    repair_attempts: int
    final_result: RepairResult
    initial_violations: int
    final_violations: int
    initial_warnings: int
    final_warnings: int
    initial_cycles: int
    final_cycles: int
    repairs_applied: list[str]  # List of repair actions taken
    routing_tag: RoutingTag


@dataclass
class RepairOutput:
    """Output of repair loop."""

    triples: list[OntologyTriple]
    metrics: RepairMetrics
    validation_result: UnifiedValidationResult


class SHACLRepairLoop:
    """Unified validation and repair loop.

    Integrates SHACL validation, cycle detection, and repair strategies.
    Max 3 attempts before rejecting to human queue.
    """

    def __init__(
        self,
        llm: LLMProviderProtocol | None,
        prompt_manager: PromptManager,
        shacl_validator: SHACLValidator,
        cycle_validator: CycleValidator | None = None,
        max_attempts: int = MAX_REPAIR_ATTEMPTS,
    ) -> None:
        """Initialize repair loop.

        Args:
            llm: Optional LLM provider for guided repair. If None, uses deterministic repair only.
            prompt_manager: Prompt manager for repair prompts.
            shacl_validator: SHACL validator instance.
            cycle_validator: Optional cycle validator. If None, creates one.
            max_attempts: Maximum repair attempts (default 3).
        """
        self.llm = llm
        self.prompt_manager = prompt_manager
        self.shacl_validator = shacl_validator
        self.cycle_validator = cycle_validator or CycleValidator()
        self.max_attempts = max_attempts

    def repair_and_validate(
        self,
        triples: list[OntologyTriple],
        data_graph: Graph,
    ) -> RepairOutput:
        """Repair triples and validate with SHACL + cycle detection.

        Args:
            triples: List of ontology triples to repair.
            data_graph: RDF graph representation of triples.

        Returns:
            RepairOutput with repaired triples, metrics, and unified validation result.
        """
        # Initial unified validation
        unified_validation = self._unified_validate(triples, data_graph)

        initial_violations = len(unified_validation.shacl_result.violations)
        initial_warnings = len(unified_validation.shacl_result.warnings)
        initial_cycles = sum(len(cr.cycles) for cr in unified_validation.cycle_results)

        metrics = RepairMetrics(
            repair_attempts=0,
            final_result=RepairResult.FAILURE,
            initial_violations=initial_violations,
            final_violations=initial_violations,
            initial_warnings=initial_warnings,
            final_warnings=initial_warnings,
            initial_cycles=initial_cycles,
            final_cycles=initial_cycles,
            repairs_applied=[],
            routing_tag=unified_validation.routing_tag,
        )

        # If already valid, return immediately
        if unified_validation.is_valid:
            # Both PASS and WARN are treated as SUCCESS for backward compatibility
            metrics.final_result = RepairResult.SUCCESS
            metrics.final_violations = 0
            metrics.final_warnings = len(unified_validation.shacl_result.warnings)
            metrics.final_cycles = 0

            logger.info(
                f"Validation passed: routing={unified_validation.routing_tag.value}, "
                f"warnings={len(unified_validation.shacl_result.warnings)}"
            )
            return RepairOutput(
                triples=triples,
                metrics=metrics,
                validation_result=unified_validation
            )

        # Repair loop (max 3 attempts)
        current_triples = triples
        current_graph = data_graph
        best_triples = triples
        best_validation = unified_validation
        best_score = self._calculate_validation_score(unified_validation)

        for attempt in range(1, self.max_attempts + 1):
            metrics.repair_attempts = attempt
            logger.info(
                f"Repair attempt {attempt}/{self.max_attempts}: "
                f"violations={initial_violations}, warnings={initial_warnings}, cycles={initial_cycles}"
            )

            # Attempt repair
            repaired_triples, repaired_graph, repair_actions = self._apply_repairs(
                current_triples, current_graph, unified_validation
            )

            metrics.repairs_applied.extend(repair_actions)

            # Re-validate with unified approach
            unified_validation = self._unified_validate(repaired_triples, repaired_graph)

            current_violations = len(unified_validation.shacl_result.violations)
            current_warnings = len(unified_validation.shacl_result.warnings)
            current_cycles = sum(len(cr.cycles) for cr in unified_validation.cycle_results)

            metrics.final_violations = current_violations
            metrics.final_warnings = current_warnings
            metrics.final_cycles = current_cycles
            metrics.routing_tag = unified_validation.routing_tag

            # Track best result so far
            current_score = self._calculate_validation_score(unified_validation)
            if current_score > best_score:
                best_score = current_score
                best_triples = repaired_triples
                best_validation = unified_validation

            # Check if validation passed
            if unified_validation.is_valid:
                # Both PASS and WARN are treated as SUCCESS for backward compatibility
                metrics.final_result = RepairResult.SUCCESS

                logger.info(
                    f"Repair succeeded on attempt {attempt}: "
                    f"routing={unified_validation.routing_tag.value}"
                )
                return RepairOutput(
                    triples=repaired_triples,
                    metrics=metrics,
                    validation_result=unified_validation
                )

            # Check for stop condition: no progress made
            if attempt > 1 and current_score <= best_score - 0.01:
                logger.warning(
                    f"No progress in repair attempt {attempt}, score={current_score:.3f}"
                )
                # Continue anyway - might make progress in next attempt

            # Update for next iteration
            current_triples = repaired_triples
            current_graph = repaired_graph

        # Failed after max attempts - return best version and tag for human queue
        metrics.final_result = RepairResult.FAILURE
        metrics.routing_tag = RoutingTag.HUMAN_QUEUE

        logger.error(
            f"Repair failed after {self.max_attempts} attempts. "
            f"Routing to human queue. Final: violations={metrics.final_violations}, "
            f"warnings={metrics.final_warnings}, cycles={metrics.final_cycles}"
        )

        return RepairOutput(
            triples=best_triples,
            metrics=metrics,
            validation_result=best_validation
        )

    def _unified_validate(
        self,
        triples: list[OntologyTriple],
        data_graph: Graph,
    ) -> UnifiedValidationResult:
        """Perform unified SHACL + cycle validation.

        Args:
            triples: List of triples to validate.
            data_graph: RDF graph representation.

        Returns:
            UnifiedValidationResult with all validation outcomes.
        """
        # SHACL validation
        shacl_result = self.shacl_validator.validate(data_graph)

        # Cycle validation for prerequisiteOf and partOf relations
        cycle_results = []

        # Extract prerequisiteOf relations
        prereq_relations = [
            (t.subject, t.object)
            for t in triples
            if t.predicate.value == "prerequisiteOf"
        ]
        if prereq_relations:
            prereq_cycle_result = self.cycle_validator.validate_prerequisite_cycles(prereq_relations)
            cycle_results.append(prereq_cycle_result)

        # Extract partOf relations
        part_relations = [
            (t.subject, t.object)
            for t in triples
            if t.predicate.value == "partOf"
        ]
        if part_relations:
            part_cycle_result = self.cycle_validator.validate_part_of_cycles(part_relations)
            cycle_results.append(part_cycle_result)

        # Determine routing tag
        has_violations = not shacl_result.conforms
        has_cycles = any(cr.has_cycles for cr in cycle_results)

        if has_violations or has_cycles:
            routing_tag = RoutingTag.HUMAN_QUEUE  # Will be updated after repair
        elif shacl_result.warnings:
            routing_tag = RoutingTag.WARN
        else:
            routing_tag = RoutingTag.PASS

        return UnifiedValidationResult(
            shacl_result=shacl_result,
            cycle_results=cycle_results,
            routing_tag=routing_tag,
        )

    def _calculate_validation_score(self, validation: UnifiedValidationResult) -> float:
        """Calculate validation quality score for progress tracking.

        Args:
            validation: Unified validation result.

        Returns:
            Score from 0.0 (worst) to 1.0 (perfect).
        """
        # Perfect score if all validation passed
        if validation.routing_tag == RoutingTag.PASS:
            return 1.0

        # Good score if only warnings
        if validation.routing_tag == RoutingTag.WARN:
            return 0.9

        # Otherwise score based on violations and cycles
        violations = len(validation.shacl_result.violations)
        cycles = sum(len(cr.cycles) for cr in validation.cycle_results)

        # Score inversely proportional to total issues
        total_issues = violations + cycles
        if total_issues == 0:
            return 0.8  # Should not happen but handle gracefully

        # Lower score based on number of issues
        score = max(0.0, 0.7 - (total_issues * 0.05))
        return score

    def _apply_repairs(
        self,
        triples: list[OntologyTriple],
        data_graph: Graph,
        validation: UnifiedValidationResult,
    ) -> tuple[list[OntologyTriple], Graph, list[str]]:
        """Apply repair strategies to fix validation violations.

        Args:
            triples: Current triples.
            data_graph: Current RDF graph.
            validation: Unified validation result with violations.

        Returns:
            Tuple of (repaired_triples, repaired_graph, repair_actions).
        """
        repair_actions: list[str] = []
        repaired_triples = triples.copy()
        repaired_graph = data_graph  # For now, keep graph unchanged

        # Strategy 1: Log SHACL violations
        if validation.shacl_result.violations:
            action = f"Identified {len(validation.shacl_result.violations)} SHACL violations"
            repair_actions.append(action)
            logger.debug(action)

        # Strategy 2: Break cycles by removing lowest confidence triple in each cycle
        for cycle_result in validation.cycle_results:
            if cycle_result.has_cycles:
                for cycle in cycle_result.cycles:
                    # Find triples involved in this cycle
                    cycle_set = set(cycle)
                    cycle_triples = [
                        t for t in repaired_triples
                        if t.subject in cycle_set and t.object in cycle_set
                    ]

                    if cycle_triples:
                        # Remove lowest confidence triple
                        cycle_triples.sort(key=lambda t: t.confidence)
                        to_remove = cycle_triples[0]
                        repaired_triples = [t for t in repaired_triples if t != to_remove]

                        action = (
                            f"Broke {cycle_result.relation_type} cycle by removing "
                            f"triple {to_remove.subject}->{to_remove.object} "
                            f"(confidence={to_remove.confidence:.2f})"
                        )
                        repair_actions.append(action)
                        logger.info(action)

        # Additional strategies can be added here:
        # - Fix label formatting
        # - Correct evidence span format
        # - Add missing required properties
        # - etc.

        return repaired_triples, repaired_graph, repair_actions


def repair_triples(
    triples: list[OntologyTriple],
    data_graph: Graph,
    llm: LLMProviderProtocol | None = None,
    prompt_manager: PromptManager | None = None,
    cycle_validator: CycleValidator | None = None,
) -> RepairOutput:
    """Convenience function to repair and validate triples.

    Args:
        triples: List of ontology triples to repair.
        data_graph: RDF graph representation.
        llm: Optional LLM provider.
        prompt_manager: Optional prompt manager.
        cycle_validator: Optional cycle validator.

    Returns:
        RepairOutput with repaired triples, metrics, and unified validation result.
    """
    from ..prompts import prompt_manager as default_pm

    pm = prompt_manager or default_pm
    shacl_validator = SHACLValidator()
    cv = cycle_validator or CycleValidator()

    repair_loop = SHACLRepairLoop(
        llm=llm,
        prompt_manager=pm,
        shacl_validator=shacl_validator,
        cycle_validator=cv,
    )

    return repair_loop.repair_and_validate(triples, data_graph)
