"""
Contradiction detector for ontology relations.

Detects logical contradictions in extracted relations:
- Asymmetric inverse violations (e.g., A prerequisiteOf B AND B prerequisiteOf A)
- Type mismatches (e.g., entity with wrong type for predicate domain/range)
- Budget counter violations (unexpected patterns)
"""

from dataclasses import dataclass
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple


class ContradictionType(Enum):
    """Types of contradictions that can be detected."""

    ASYMMETRIC_INVERSE = "asymmetric_inverse"
    TYPE_MISMATCH = "type_mismatch"
    BUDGET_VIOLATION = "budget_violation"


@dataclass
class Contradiction:
    """A detected contradiction."""

    type: ContradictionType
    severity: str  # "error" or "warning"
    relation_ids: List[str]  # IDs of contradicting relations
    description: str
    suggestion: Optional[str] = None


@dataclass
class ContradictionReport:
    """Report of all detected contradictions."""

    contradictions: List[Contradiction]
    error_count: int
    warning_count: int

    @property
    def has_errors(self) -> bool:
        return self.error_count > 0

    @property
    def has_warnings(self) -> bool:
        return self.warning_count > 0

    def __str__(self) -> str:
        if not self.contradictions:
            return "No contradictions detected"
        return (
            f"{self.error_count} error(s), {self.warning_count} warning(s): "
            f"{len(self.contradictions)} total contradiction(s)"
        )


@dataclass
class Relation:
    """A relation triple for contradiction detection."""

    id: str
    subject: str  # Entity ID
    subject_type: str  # Entity type
    predicate: str
    object: str  # Entity ID
    object_type: str  # Entity type


class ContradictionDetector:
    """
    Detects logical contradictions in ontology relations.

    Checks:
    1. Asymmetric inverse violations (prerequisiteOf, partOf)
    2. Type mismatches against domain/range constraints
    3. Budget counter violations (statistical anomalies)
    """

    # Predicates with asymmetric inverse constraints
    ASYMMETRIC_PREDICATES = {
        "prerequisiteOf",  # If A prerequisiteOf B, then NOT B prerequisiteOf A
        "partOf",          # If A partOf B, then NOT B partOf A
    }

    # Domain and range type constraints (aligned with OntologyClass enum in constants.py)
    # Format: predicate -> (allowed_subject_types, allowed_object_types)
    # OntologyClass values: Concept, Procedure, Term, Role, Tool, Policy, Metric, Reference, Skill
    #
    # TYPE_CONSTRAINTS: Only relations with domain/range restrictions
    # Relations omitted from this dict have no type constraints (Any → Any):
    #   - prerequisiteOf, partOf (flexible, validated only for cycles/asymmetric inverse)
    TYPE_CONSTRAINTS: Dict[str, Tuple[Set[str], Set[str]]] = {
        # Core relations
        "hasDomain": (
            {"Concept", "Procedure", "Term"},
            {"Concept"}
        ),
        "requiresSkill": (
            {"Procedure", "Role"},
            {"Skill"}
        ),
        "assessedBy": (
            {"Skill", "Concept"},
            {"Procedure"}
        ),
        "atLevel": (
            {"Skill", "Concept"},
            {"Concept"}
        ),
        # Association relations
        "usesTool": (
            {"Procedure", "Role"},
            {"Tool"}
        ),
        "governedBy": (
            {"Procedure", "Concept", "Term"},
            {"Policy"}
        ),
        "relatedTo": (
            {"Concept", "Procedure", "Term", "Skill", "Tool"},  # Content types only as subject
            {"Concept", "Procedure", "Term", "Skill", "Tool"},  # Content types only as object
        ),
        "measuredBy": (
            {"Procedure", "Concept"},
            {"Metric"}
        ),
        # Role relations — STRICT
        "performedBy": (
            {"Procedure"},
            {"Role"}
        ),
        "hasResponsibility": (
            {"Role"},
            {"Procedure", "Concept"}
        ),
    }

    # Budget counters: max expected occurrences per entity (WS5 Phase 1)
    MAX_OUTGOING_PER_PREDICATE = {
        "prerequisiteOf": 5,  # One thing shouldn't require >5 prerequisites
        "partOf": 3,          # One thing shouldn't be part of >3 parents
        "hasDomain": 2,       # One topic shouldn't span >2 domains
        "requiresSkill": 4,   # One task shouldn't require >4 skills
        "assessedBy": 3,      # One objective shouldn't have >3 assessments
        "relatedTo": 3,       # Max 3 relatedTo per entity — it's a last-resort predicate
    }

    def __init__(self):
        pass

    def detect(self, relations: List[Relation]) -> ContradictionReport:
        """
        Detect all contradictions in a set of relations.

        Args:
            relations: List of Relation objects to check

        Returns:
            ContradictionReport with all detected contradictions
        """
        contradictions: List[Contradiction] = []

        # Check asymmetric inverse violations
        contradictions.extend(self._detect_asymmetric_inverse(relations))

        # Check type mismatches
        contradictions.extend(self._detect_type_mismatches(relations))

        # Check budget violations
        contradictions.extend(self._detect_budget_violations(relations))

        # Count errors vs warnings
        error_count = sum(1 for c in contradictions if c.severity == "error")
        warning_count = sum(1 for c in contradictions if c.severity == "warning")

        return ContradictionReport(
            contradictions=contradictions,
            error_count=error_count,
            warning_count=warning_count
        )

    def _detect_asymmetric_inverse(
        self,
        relations: List[Relation]
    ) -> List[Contradiction]:
        """Detect asymmetric inverse violations."""
        contradictions = []

        # Group relations by predicate
        by_predicate: Dict[str, List[Relation]] = {}
        for rel in relations:
            if rel.predicate in self.ASYMMETRIC_PREDICATES:
                if rel.predicate not in by_predicate:
                    by_predicate[rel.predicate] = []
                by_predicate[rel.predicate].append(rel)

        # Check each asymmetric predicate
        for predicate, rels in by_predicate.items():
            # Build edge set for quick lookup
            edges: Set[Tuple[str, str]] = {
                (r.subject, r.object) for r in rels
            }

            # Check for inverse edges
            for rel in rels:
                inverse_edge = (rel.object, rel.subject)
                if inverse_edge in edges:
                    # Find the inverse relation
                    inverse_rel = next(
                        r for r in rels
                        if r.subject == rel.object and r.object == rel.subject
                    )

                    # Only report once per pair (avoid duplicates)
                    if rel.id < inverse_rel.id:
                        contradictions.append(Contradiction(
                            type=ContradictionType.ASYMMETRIC_INVERSE,
                            severity="error",
                            relation_ids=[rel.id, inverse_rel.id],
                            description=(
                                f"Asymmetric inverse violation: "
                                f"{rel.subject} {predicate} {rel.object} AND "
                                f"{rel.object} {predicate} {rel.subject}"
                            ),
                            suggestion=f"Remove one of the {predicate} relations"
                        ))

        return contradictions

    def _detect_type_mismatches(
        self,
        relations: List[Relation]
    ) -> List[Contradiction]:
        """Detect type constraint violations."""
        contradictions = []

        for rel in relations:
            if rel.predicate not in self.TYPE_CONSTRAINTS:
                continue

            allowed_subject_types, allowed_object_types = self.TYPE_CONSTRAINTS[rel.predicate]

            # Check subject type
            if rel.subject_type not in allowed_subject_types:
                contradictions.append(Contradiction(
                    type=ContradictionType.TYPE_MISMATCH,
                    severity="error",
                    relation_ids=[rel.id],
                    description=(
                        f"Type mismatch: {rel.predicate} requires subject type in "
                        f"{allowed_subject_types}, got {rel.subject_type}"
                    ),
                    suggestion=f"Verify entity type for {rel.subject}"
                ))

            # Check object type
            if rel.object_type not in allowed_object_types:
                contradictions.append(Contradiction(
                    type=ContradictionType.TYPE_MISMATCH,
                    severity="error",
                    relation_ids=[rel.id],
                    description=(
                        f"Type mismatch: {rel.predicate} requires object type in "
                        f"{allowed_object_types}, got {rel.object_type}"
                    ),
                    suggestion=f"Verify entity type for {rel.object}"
                ))

        return contradictions

    def _detect_budget_violations(
        self,
        relations: List[Relation]
    ) -> List[Contradiction]:
        """Detect budget counter violations."""
        contradictions = []

        # Count outgoing relations per entity per predicate
        outgoing_counts: Dict[Tuple[str, str], int] = {}  # (subject, predicate) -> count

        for rel in relations:
            key = (rel.subject, rel.predicate)
            outgoing_counts[key] = outgoing_counts.get(key, 0) + 1

        # Check against budgets
        for (subject, predicate), count in outgoing_counts.items():
            if predicate not in self.MAX_OUTGOING_PER_PREDICATE:
                continue

            max_allowed = self.MAX_OUTGOING_PER_PREDICATE[predicate]
            if count > max_allowed:
                # Find all relations for this subject+predicate
                violating_rels = [
                    r.id for r in relations
                    if r.subject == subject and r.predicate == predicate
                ]

                contradictions.append(Contradiction(
                    type=ContradictionType.BUDGET_VIOLATION,
                    severity="warning",
                    relation_ids=violating_rels,
                    description=(
                        f"Budget violation: {subject} has {count} outgoing "
                        f"{predicate} relations (max {max_allowed})"
                    ),
                    suggestion=f"Review and consolidate {predicate} relations"
                ))

        return contradictions
