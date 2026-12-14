"""Integration tests for P0 predicate precision rules.

Tests the golden-set false positive patterns from the WS5 annotation report.
Each test is named after the golden-set relation ID (rel_NNN pattern).

API note:
    pf.filter(triples) → (accepted: list[OntologyTriple], rejected: list[dict])
    rejected[i] = {triple: dict, reason_code: str, reason_detail: str, rejection_timestamp: str}
"""
import pytest

# The filter module is created by R3 — skip gracefully if not yet available
predicate_quality_filter = pytest.importorskip(
    "vopa.v14.ontology.predicate_quality_filter",
    reason="predicate_quality_filter module not yet available (waiting for R3)",
)
PredicateQualityFilter = predicate_quality_filter.PredicateQualityFilter

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
from vopa.v14.ontology.contradiction_detector import ContradictionDetector, Relation
from vopa.v14.ontology.schema import EvidenceSpan, OntologyTriple


def _make_triple(
    subject: str,
    subject_class: OntologyClass,
    predicate: OntologyPredicate,
    obj: str,
    object_class: OntologyClass,
    evidence_text: str,
    confidence: float = 0.85,
) -> OntologyTriple:
    """Helper to create OntologyTriple for testing."""
    return OntologyTriple(
        subject=subject,
        subject_class=subject_class,
        predicate=predicate,
        object=obj,
        object_class=object_class,
        confidence=confidence,
        evidence_span=EvidenceSpan(
            chunk_id="test_chunk",
            start_offset=0,
            end_offset=max(1, len(evidence_text)),
            text_snippet=evidence_text,
        ),
    )


def _is_accepted(triple: OntologyTriple, accepted: list[OntologyTriple]) -> bool:
    """Check if a triple is in the accepted list."""
    return triple in accepted


def _is_rejected(triple: OntologyTriple, rejected: list[dict]) -> bool:
    """Check if a triple appears in the rejected records (by subject+predicate+object)."""
    for record in rejected:
        t = record.get("triple", {})
        if (
            t.get("subject") == triple.subject
            and t.get("predicate") == triple.predicate.value
            and t.get("object") == triple.object
        ):
            return True
    return False


@pytest.fixture
def pf():
    return PredicateQualityFilter()


@pytest.fixture
def detector():
    return ContradictionDetector()


# ---------------------------------------------------------------------------
# Golden-set false positive patterns (from ws5_final_golden_set.json)
# ---------------------------------------------------------------------------

class TestGoldenSetFalsePositives:
    """Each test corresponds to a false-positive triple from the golden set."""

    def test_rel_053_pattern_uses_tool_inferred_tool_filtered(self, pf):
        """rel_053: usesTool with inferred (not co-occurring) tool → filtered.

        Pattern: Strumento Value Stream Mapping → Visual Mapping Tool
        Tool name is a generic category label, not mentioned in source text.
        Also: Tool subject cannot usesTool another tool (PF_USES_TOOL_SUBJECT_TYPE).
        """
        triple = _make_triple(
            subject="Strumento Value Stream Mapping",
            subject_class=OntologyClass.TOOL,
            predicate=OntologyPredicate.USES_TOOL,
            obj="Visual Mapping Tool",
            object_class=OntologyClass.TOOL,
            evidence_text=(
                "Il Value Stream Mapping è una tecnica visuale per analizzare il flusso di valore."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "rel_053 pattern: usesTool with inferred tool or Tool subject must be filtered"
        )
        assert not _is_accepted(triple, accepted)

    def test_rel_131_pattern_has_responsibility_procedure_subject_filtered(self, pf):
        """rel_131: hasResponsibility with Procedure subject → filtered.

        Pattern: Processo Audit hasResponsibility Non Conformità
        Subject is a process, not a role — type constraint violated.
        """
        triple = _make_triple(
            subject="Processo Audit",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.HAS_RESPONSIBILITY,
            obj="Non Conformità",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "Il Processo Audit identifica e gestisce le Non Conformità."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "rel_131 pattern: hasResponsibility with Procedure subject must be filtered"
        )
        assert not _is_accepted(triple, accepted)

    def test_rel_146_pattern_has_responsibility_policy_subject_filtered(self, pf):
        """rel_146: hasResponsibility with Policy subject → filtered.

        Pattern: Regolamento SOX hasResponsibility Compito Compliance Audit
        Regulations impose responsibilities but do not 'hold' them.
        """
        triple = _make_triple(
            subject="Regolamento SOX",
            subject_class=OntologyClass.POLICY,
            predicate=OntologyPredicate.HAS_RESPONSIBILITY,
            obj="Compito Compliance Audit",
            object_class=OntologyClass.PROCEDURE,
            evidence_text=(
                "Il Regolamento SOX richiede audit di conformità annuali per le società quotate."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "rel_146 pattern: hasResponsibility with Policy subject must be filtered"
        )
        assert not _is_accepted(triple, accepted)

    def test_rel_018_pattern_governed_by_non_normative_object_filtered(self, pf):
        """rel_018: governedBy with non-normative object → filtered.

        Pattern: Policy Password Policy governedBy Concetto Authentication
        Authentication is a concept, not a normative artifact.
        """
        triple = _make_triple(
            subject="Password Policy",
            subject_class=OntologyClass.POLICY,
            predicate=OntologyPredicate.GOVERNED_BY,
            obj="Concetto Authentication",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "La Password Policy si basa su principi di autenticazione."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "rel_018 pattern: governedBy with Concept object (no normative language) must be filtered"
        )
        assert not _is_accepted(triple, accepted)

    def test_rel_003_pattern_assessed_by_without_assessment_vehicle_filtered(self, pf):
        """rel_003: assessedBy without formal assessment vehicle → filtered.

        Pattern: Procedura Monitoraggio assessedBy Punto Critico CCP
        CCP is a critical control point (concept), not an assessment vehicle.
        """
        triple = _make_triple(
            subject="Procedura Monitoraggio",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.ASSESSED_BY,
            obj="Punto Critico CCP",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "La Procedura Monitoraggio analizza i Punti Critici CCP nel sistema HACCP."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "rel_003 pattern: assessedBy with non-assessment vehicle must be filtered"
        )
        assert not _is_accepted(triple, accepted)

    def test_rel_017_pattern_prerequisite_reversed_direction_filtered(self, pf):
        """rel_017: prerequisiteOf with reversed direction → filtered.

        Pattern: Tecnica MFA prerequisiteOf Concetto Authentication
        MFA is a technique within authentication; authentication concept is
        the prerequisite for MFA, not vice versa.
        """
        triple = _make_triple(
            subject="Tecnica MFA",
            subject_class=OntologyClass.CONCEPT,
            predicate=OntologyPredicate.PREREQUISITE_OF,
            obj="Concetto Authentication",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "La Tecnica MFA si basa sui concetti fondamentali di autenticazione."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "rel_017 pattern: prerequisiteOf with reversed direction must be filtered"
        )
        assert not _is_accepted(triple, accepted)

    def test_rel_008_pattern_performed_by_role_not_in_evidence_filtered(self, pf):
        """rel_008: performedBy with role not in evidence → filtered.

        Pattern: Formazione Sicurezza performedBy Responsabile Sicurezza
        Role is mentioned nearby but no binding verb connects to this specific task.
        """
        triple = _make_triple(
            subject="Formazione Sicurezza",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.PERFORMED_BY,
            obj="Responsabile Sicurezza",
            object_class=OntologyClass.ROLE,
            evidence_text=(
                "La formazione sulla sicurezza copre DPI e procedure di emergenza."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "rel_008 pattern: performedBy with role not in evidence must be filtered"
        )
        assert not _is_accepted(triple, accepted)


# ---------------------------------------------------------------------------
# Contradiction detector catches type mismatches
# ---------------------------------------------------------------------------

class TestContradictionDetectorTypeMismatches:
    """ContradictionDetector catches hasResponsibility and performedBy violations."""

    def test_contradiction_catches_has_responsibility_type_mismatch(self, detector):
        """ContradictionDetector flags hasResponsibility with non-Role subject."""
        relations = [
            Relation(
                id="rel_131",
                subject="Processo Audit",
                subject_type="Procedure",
                predicate="hasResponsibility",
                object="Non Conformità",
                object_type="Concept",
            )
        ]
        report = detector.detect(relations)
        assert report.has_errors, (
            "hasResponsibility with Procedure subject should generate a type mismatch error"
        )
        assert any(
            "hasResponsibility" in c.description for c in report.contradictions
        )

    def test_contradiction_catches_performed_by_type_mismatch(self, detector):
        """ContradictionDetector flags performedBy with non-Procedure subject."""
        relations = [
            Relation(
                id="rel_bad",
                subject="Concetto Authentication",
                subject_type="Concept",  # wrong — must be Procedure
                predicate="performedBy",
                object="Auditor",
                object_type="Role",
            )
        ]
        report = detector.detect(relations)
        assert report.has_errors, (
            "performedBy with Concept subject should generate a type mismatch error"
        )


# ---------------------------------------------------------------------------
# Strong predicates not regressed
# ---------------------------------------------------------------------------

class TestStrongPredicatesNotRegressed:
    """hasDomain and requiresSkill precision must not be affected."""

    def test_has_domain_stays_valid(self, pf):
        """hasDomain triple with valid evidence → not filtered."""
        triple = _make_triple(
            subject="Concetto HACCP",
            subject_class=OntologyClass.CONCEPT,
            predicate=OntologyPredicate.HAS_DOMAIN,
            obj="Concetto Sicurezza Alimentare",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "Il sistema HACCP appartiene al dominio della sicurezza alimentare."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_accepted(triple, accepted), (
            "hasDomain must not be filtered by P0 precision rules"
        )
        assert not _is_rejected(triple, rejected)

    def test_requires_skill_not_regressed(self, pf):
        """requiresSkill triple → not filtered (high-precision predicate)."""
        triple = _make_triple(
            subject="Procedura Audit",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.REQUIRES_SKILL,
            obj="Skill Analisi Dati",
            object_class=OntologyClass.SKILL,
            evidence_text=(
                "La Procedura Audit richiede competenze avanzate di Skill Analisi Dati."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_accepted(triple, accepted), (
            "requiresSkill must not be filtered by P0 precision rules"
        )
        assert not _is_rejected(triple, rejected)


# ---------------------------------------------------------------------------
# Batch filtering stats
# ---------------------------------------------------------------------------

class TestBatchFilteringStats:
    """All 6 P0 predicates filtered in a batch → correct stats."""

    def test_all_six_p0_predicates_filtered_in_batch(self, pf):
        """Batch with one invalid triple per P0 predicate → all 6 rejected."""
        # Each triple is a clear false positive from the golden set patterns
        false_positives = [
            # usesTool: tool not in evidence
            _make_triple(
                subject="Compito Security Assessment",
                subject_class=OntologyClass.PROCEDURE,
                predicate=OntologyPredicate.USES_TOOL,
                obj="Vulnerability Scanner",
                object_class=OntologyClass.TOOL,
                evidence_text=(
                    "Il Compito Security Assessment verifica la conformità della rete."
                ),
            ),
            # hasResponsibility: Procedure subject
            _make_triple(
                subject="Processo Audit",
                subject_class=OntologyClass.PROCEDURE,
                predicate=OntologyPredicate.HAS_RESPONSIBILITY,
                obj="Non Conformità",
                object_class=OntologyClass.CONCEPT,
                evidence_text=(
                    "Il Processo Audit identifica le Non Conformità."
                ),
            ),
            # governedBy: no normative language
            _make_triple(
                subject="Password Policy",
                subject_class=OntologyClass.POLICY,
                predicate=OntologyPredicate.GOVERNED_BY,
                obj="Concetto Authentication",
                object_class=OntologyClass.CONCEPT,
                evidence_text=(
                    "La Password Policy si basa su principi di autenticazione."
                ),
            ),
            # assessedBy: non-assessment vehicle
            _make_triple(
                subject="Procedura Monitoraggio",
                subject_class=OntologyClass.PROCEDURE,
                predicate=OntologyPredicate.ASSESSED_BY,
                obj="Punto Critico CCP",
                object_class=OntologyClass.CONCEPT,
                evidence_text=(
                    "La Procedura Monitoraggio analizza i Punti Critici."
                ),
            ),
            # performedBy: role not in evidence
            _make_triple(
                subject="Formazione Sicurezza",
                subject_class=OntologyClass.PROCEDURE,
                predicate=OntologyPredicate.PERFORMED_BY,
                obj="Responsabile Sicurezza",
                object_class=OntologyClass.ROLE,
                evidence_text=(
                    "La formazione sulla sicurezza copre i DPI e le procedure."
                ),
            ),
            # prerequisiteOf: no directional keyword
            _make_triple(
                subject="Tecnica ABC Analysis",
                subject_class=OntologyClass.CONCEPT,
                predicate=OntologyPredicate.PREREQUISITE_OF,
                obj="Compito Demand Forecasting",
                object_class=OntologyClass.PROCEDURE,
                evidence_text=(
                    "Il testo associa ABC analysis all'ottimizzazione dell'inventario."
                ),
            ),
        ]
        accepted, rejected = pf.filter(false_positives)
        assert len(rejected) == 6, (
            f"All 6 P0 false positives should be rejected, got {len(rejected)} rejected"
        )
        assert len(accepted) == 0, (
            f"No P0 false positives should be accepted, got {len(accepted)} accepted"
        )
