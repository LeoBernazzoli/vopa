"""
Tests for contradiction detector (asymmetric inverse, type mismatch, budget violations).
"""

import pytest

from vopa.v14.ontology.contradiction_detector import (
    Contradiction,
    ContradictionDetector,
    ContradictionReport,
    ContradictionType,
    Relation,
)


class TestContradictionDetector:
    """Test contradiction detection in ontology relations."""

    def test_no_contradictions_empty(self):
        """Empty relation set should have no contradictions."""
        detector = ContradictionDetector()
        report = detector.detect([])

        assert len(report.contradictions) == 0
        assert report.error_count == 0
        assert report.warning_count == 0
        assert not report.has_errors
        assert not report.has_warnings

    def test_asymmetric_inverse_prerequisite(self):
        """Detect A prerequisiteOf B AND B prerequisiteOf A."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "A", "Objective", "prerequisiteOf", "B", "Objective"),
            Relation("r2", "B", "Objective", "prerequisiteOf", "A", "Objective"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        assert len(report.contradictions) >= 1
        contradiction = report.contradictions[0]
        assert contradiction.type == ContradictionType.ASYMMETRIC_INVERSE
        assert contradiction.severity == "error"
        assert set(contradiction.relation_ids) == {"r1", "r2"}

    def test_asymmetric_inverse_part_of(self):
        """Detect A partOf B AND B partOf A."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Topic1", "Topic", "partOf", "Domain1", "Domain"),
            Relation("r2", "Domain1", "Domain", "partOf", "Topic1", "Topic"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        contradiction = next(
            c for c in report.contradictions
            if c.type == ContradictionType.ASYMMETRIC_INVERSE
        )
        assert "partOf" in contradiction.description

    def test_no_asymmetric_inverse_one_way(self):
        """One-way prerequisiteOf should not trigger error."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "A", "Objective", "prerequisiteOf", "B", "Objective"),
            Relation("r2", "B", "Objective", "prerequisiteOf", "C", "Objective"),
        ]
        report = detector.detect(relations)

        # Should have no asymmetric inverse errors
        asymmetric_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.ASYMMETRIC_INVERSE
        ]
        assert len(asymmetric_errors) == 0

    def test_type_mismatch_subject(self):
        """Detect wrong subject type for predicate."""
        detector = ContradictionDetector()
        relations = [
            # hasDomain requires Concept/Procedure/Term subject, not Role
            Relation("r1", "Role1", "Role", "hasDomain", "Concept1", "Concept"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        contradiction = next(
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        )
        assert "subject type" in contradiction.description or "Content" in contradiction.description

    def test_type_mismatch_object(self):
        """Detect wrong object type for predicate."""
        detector = ContradictionDetector()
        relations = [
            # hasDomain requires Concept object, not Procedure
            Relation("r1", "Concept1", "Concept", "hasDomain", "Procedure1", "Procedure"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        contradiction = next(
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        )
        assert "object type" in contradiction.description or "Concept" in contradiction.description

    def test_valid_types_no_mismatch(self):
        """Valid types should not trigger errors."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Concept1", "Concept", "hasDomain", "Concept2", "Concept"),
            Relation("r2", "Procedure1", "Procedure", "requiresSkill", "Skill1", "Skill"),
        ]
        report = detector.detect(relations)

        # Should have no type mismatch errors
        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) == 0

    def test_budget_violation_prerequisite(self):
        """Detect entity with too many prerequisiteOf relations."""
        detector = ContradictionDetector()
        # MAX_OUTGOING_PER_PREDICATE["prerequisiteOf"] = 5
        relations = [
            Relation(f"r{i}", "A", "Objective", "prerequisiteOf", f"B{i}", "Objective")
            for i in range(6)  # 6 prerequisites (max is 5)
        ]
        report = detector.detect(relations)

        assert report.has_warnings
        contradiction = next(
            c for c in report.contradictions
            if c.type == ContradictionType.BUDGET_VIOLATION
        )
        assert contradiction.severity == "warning"
        assert "prerequisiteOf" in contradiction.description
        assert len(contradiction.relation_ids) == 6

    def test_budget_violation_part_of(self):
        """Detect entity with too many partOf relations."""
        detector = ContradictionDetector()
        # MAX_OUTGOING_PER_PREDICATE["partOf"] = 3
        relations = [
            Relation(f"r{i}", "Topic1", "Topic", "partOf", f"Domain{i}", "Domain")
            for i in range(4)  # 4 parents (max is 3)
        ]
        report = detector.detect(relations)

        assert report.has_warnings
        contradiction = next(
            c for c in report.contradictions
            if c.type == ContradictionType.BUDGET_VIOLATION
        )
        assert "partOf" in contradiction.description

    def test_budget_ok_under_limit(self):
        """Budget should not trigger if under limit."""
        detector = ContradictionDetector()
        # 3 prerequisites (under max of 5)
        relations = [
            Relation(f"r{i}", "A", "Objective", "prerequisiteOf", f"B{i}", "Objective")
            for i in range(3)
        ]
        report = detector.detect(relations)

        # Should have no budget violations
        budget_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.BUDGET_VIOLATION
        ]
        assert len(budget_errors) == 0

    def test_multiple_contradiction_types(self):
        """Multiple contradiction types should all be detected."""
        detector = ContradictionDetector()
        relations = [
            # Asymmetric inverse
            Relation("r1", "A", "Objective", "prerequisiteOf", "B", "Objective"),
            Relation("r2", "B", "Objective", "prerequisiteOf", "A", "Objective"),
            # Type mismatch (Role is not valid subject for hasDomain)
            Relation("r3", "Role1", "Role", "hasDomain", "Concept1", "Concept"),
            # Budget violation (6 prerequisites)
            *[
                Relation(f"r{4+i}", "C", "Objective", "prerequisiteOf", f"D{i}", "Objective")
                for i in range(6)
            ],
        ]
        report = detector.detect(relations)

        # Should have all three types
        types_found = {c.type for c in report.contradictions}
        assert ContradictionType.ASYMMETRIC_INVERSE in types_found
        assert ContradictionType.TYPE_MISMATCH in types_found
        assert ContradictionType.BUDGET_VIOLATION in types_found

    def test_error_vs_warning_severity(self):
        """Errors and warnings should be counted separately."""
        detector = ContradictionDetector()
        relations = [
            # Error: asymmetric inverse
            Relation("r1", "A", "Objective", "prerequisiteOf", "B", "Objective"),
            Relation("r2", "B", "Objective", "prerequisiteOf", "A", "Objective"),
            # Warning: budget violation
            *[
                Relation(f"r{3+i}", "C", "Objective", "prerequisiteOf", f"D{i}", "Objective")
                for i in range(6)
            ],
        ]
        report = detector.detect(relations)

        assert report.error_count >= 1
        assert report.warning_count >= 1
        assert report.has_errors
        assert report.has_warnings

    def test_report_string_representation(self):
        """Report should have informative string representation."""
        detector = ContradictionDetector()

        # No contradictions
        report1 = detector.detect([])
        assert "No contradictions" in str(report1)

        # With contradictions
        relations = [
            Relation("r1", "A", "Concept", "prerequisiteOf", "B", "Concept"),
            Relation("r2", "B", "Concept", "prerequisiteOf", "A", "Concept"),
        ]
        report2 = detector.detect(relations)
        report_str = str(report2)
        assert "error" in report_str.lower() or "contradiction" in report_str.lower()

    def test_contradiction_suggestion_provided(self):
        """Contradictions should include helpful suggestions."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "A", "Objective", "prerequisiteOf", "B", "Objective"),
            Relation("r2", "B", "Objective", "prerequisiteOf", "A", "Objective"),
        ]
        report = detector.detect(relations)

        contradiction = report.contradictions[0]
        assert contradiction.suggestion is not None
        assert len(contradiction.suggestion) > 0

    def test_predicate_not_in_constraints_no_check(self):
        """Predicates not in TYPE_CONSTRAINTS should not be checked."""
        detector = ContradictionDetector()
        relations = [
            # Unknown predicate with mismatched types
            Relation("r1", "Entity1", "UnknownType", "customPredicate", "Entity2", "AnotherType"),
        ]
        report = detector.detect(relations)

        # Should have no type mismatch errors for unknown predicates
        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) == 0

    # --- governedBy ---

    def test_governed_by_term_subject_valid(self):
        """Term should be a valid subject type for governedBy."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Term1", "Term", "governedBy", "Policy1", "Policy"),
        ]
        report = detector.detect(relations)

        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) == 0

    def test_governed_by_procedure_subject_valid(self):
        """Procedure should remain a valid subject type for governedBy."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Proc1", "Procedure", "governedBy", "Policy1", "Policy"),
        ]
        report = detector.detect(relations)

        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) == 0

    def test_governed_by_concept_subject_valid(self):
        """Concept should remain a valid subject type for governedBy."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Concept1", "Concept", "governedBy", "Policy1", "Policy"),
        ]
        report = detector.detect(relations)

        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) == 0

    def test_governed_by_role_subject_invalid(self):
        """Role subject for governedBy should be a type mismatch."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Role1", "Role", "governedBy", "Policy1", "Policy"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) >= 1
        assert "subject type" in type_errors[0].description

    def test_governed_by_non_policy_object_invalid(self):
        """governedBy object must be Policy only."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Concept1", "Concept", "governedBy", "Concept2", "Concept"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) >= 1
        assert "object type" in type_errors[0].description

    # --- relatedTo ---

    def test_related_to_valid_content_types(self):
        """relatedTo between content types should not trigger type mismatch."""
        detector = ContradictionDetector()
        valid_pairs = [
            ("Concept", "Concept"),
            ("Concept", "Procedure"),
            ("Term", "Skill"),
            ("Skill", "Tool"),
            ("Procedure", "Term"),
        ]
        relations = [
            Relation(f"r{i}", "E1", st, "relatedTo", "E2", ot)
            for i, (st, ot) in enumerate(valid_pairs)
        ]
        report = detector.detect(relations)

        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) == 0

    def test_related_to_role_subject_invalid(self):
        """Role as subject for relatedTo should be a type mismatch."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Role1", "Role", "relatedTo", "Concept1", "Concept"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) >= 1

    def test_related_to_policy_subject_invalid(self):
        """Policy as subject for relatedTo should be a type mismatch."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Policy1", "Policy", "relatedTo", "Concept1", "Concept"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) >= 1

    def test_related_to_metric_object_invalid(self):
        """Metric as object for relatedTo should be a type mismatch."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Concept1", "Concept", "relatedTo", "Metric1", "Metric"),
        ]
        report = detector.detect(relations)

        assert report.has_errors
        type_errors = [
            c for c in report.contradictions
            if c.type == ContradictionType.TYPE_MISMATCH
        ]
        assert len(type_errors) >= 1

    def test_related_to_reference_invalid(self):
        """Reference type should not be allowed in relatedTo."""
        detector = ContradictionDetector()
        relations = [
            Relation("r1", "Reference1", "Reference", "relatedTo", "Concept1", "Concept"),
        ]
        report = detector.detect(relations)

        assert report.has_errors

    def test_related_to_budget_violation(self):
        """More than 3 relatedTo relations from one entity should trigger warning."""
        detector = ContradictionDetector()
        # 4 relatedTo (max is 3)
        relations = [
            Relation(f"r{i}", "Concept1", "Concept", "relatedTo", f"Concept{i+2}", "Concept")
            for i in range(4)
        ]
        report = detector.detect(relations)

        assert report.has_warnings
        budget_warnings = [
            c for c in report.contradictions
            if c.type == ContradictionType.BUDGET_VIOLATION
        ]
        assert len(budget_warnings) >= 1
        assert "relatedTo" in budget_warnings[0].description

    def test_related_to_budget_ok_at_limit(self):
        """Exactly 3 relatedTo relations should not trigger warning."""
        detector = ContradictionDetector()
        relations = [
            Relation(f"r{i}", "Concept1", "Concept", "relatedTo", f"Concept{i+2}", "Concept")
            for i in range(3)
        ]
        report = detector.detect(relations)

        budget_warnings = [
            c for c in report.contradictions
            if c.type == ContradictionType.BUDGET_VIOLATION
        ]
        assert len(budget_warnings) == 0
