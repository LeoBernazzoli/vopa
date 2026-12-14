"""Tests for WS5 P0 predicate quality post-filter.

Covers all 6 failing predicates with positive and negative examples.
The PredicateQualityFilter is a deterministic post-filter that rejects
triples not evidenced in source text.

API:
    pf.filter(triples) → (accepted: list[OntologyTriple], rejected: list[dict])
    Each rejected dict has: triple (serialized dict), reason_code, reason_detail,
    rejection_timestamp.
    pf.filter_stats() → dict with total_accepted, total_rejected, by_code
"""
import pytest

# The filter module is created by R3 — skip gracefully if not yet available
predicate_quality_filter = pytest.importorskip(
    "vopa.v14.ontology.predicate_quality_filter",
    reason="predicate_quality_filter module not yet available (waiting for R3)",
)
PredicateQualityFilter = predicate_quality_filter.PredicateQualityFilter

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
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
    """Check if a triple is in the rejected records (by subject+predicate+object)."""
    for record in rejected:
        t = record.get("triple", {})
        if (
            t.get("subject") == triple.subject
            and t.get("predicate") == triple.predicate.value
            and t.get("object") == triple.object
        ):
            return True
    return False


def _rejection_code(triple: OntologyTriple, rejected: list[dict]) -> str | None:
    """Return the reason_code for a rejected triple, or None if not rejected."""
    for record in rejected:
        t = record.get("triple", {})
        if (
            t.get("subject") == triple.subject
            and t.get("predicate") == triple.predicate.value
            and t.get("object") == triple.object
        ):
            return record.get("reason_code")
    return None


@pytest.fixture
def pf():
    return PredicateQualityFilter()


# ---------------------------------------------------------------------------
# usesTool
# ---------------------------------------------------------------------------

class TestUsesTool:
    """Tests for usesTool predicate filtering."""

    def test_uses_tool_tool_in_evidence_passes(self, pf):
        """usesTool: tool mentioned in evidence with verb → PASS."""
        triple = _make_triple(
            subject="Procedura Autenticazione",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.USES_TOOL,
            obj="Token Hardware",
            object_class=OntologyClass.TOOL,
            evidence_text=(
                "La Procedura Autenticazione utilizza Token Hardware per verificare l'identità."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_accepted(triple, accepted), (
            "usesTool with co-occurring tool and operative verb should be accepted"
        )
        assert not _is_rejected(triple, rejected)

    def test_uses_tool_tool_not_in_evidence_rejected(self, pf):
        """usesTool: tool NOT mentioned in evidence → REJECTED (PF_USES_TOOL_NO_COOC)."""
        triple = _make_triple(
            subject="Compito Security Assessment",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.USES_TOOL,
            obj="Vulnerability Scanner",
            object_class=OntologyClass.TOOL,
            evidence_text=(
                "Il Compito Security Assessment verifica la conformità della rete aziendale."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "usesTool without tool co-occurrence should be rejected"
        )
        assert not _is_accepted(triple, accepted)

    def test_uses_tool_no_evidence_span_text_rejected(self, pf):
        """usesTool: empty evidence text → REJECTED."""
        triple = _make_triple(
            subject="Procedura X",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.USES_TOOL,
            obj="Tool Y",
            object_class=OntologyClass.TOOL,
            evidence_text="",
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "usesTool with empty evidence should be rejected"
        )

    def test_uses_tool_rejection_reason_is_no_cooc(self, pf):
        """usesTool rejection records PF_USES_TOOL_NO_COOC reason."""
        triple = _make_triple(
            subject="Skill Monitoring",
            subject_class=OntologyClass.SKILL,
            predicate=OntologyPredicate.USES_TOOL,
            obj="Dashboard Configurazione",
            object_class=OntologyClass.TOOL,
            evidence_text=(
                "La Skill Monitoring consente di rilevare anomalie nei sistemi."
            ),
        )
        accepted, rejected = pf.filter([triple])
        code = _rejection_code(triple, rejected)
        assert code in {"PF_USES_TOOL_NO_COOC", "PF_USES_TOOL_NO_VERB"}, (
            f"Expected co-occurrence rejection, got {code}"
        )


# ---------------------------------------------------------------------------
# hasResponsibility
# ---------------------------------------------------------------------------

class TestHasResponsibility:
    """Tests for hasResponsibility predicate filtering."""

    def test_has_responsibility_role_subject_passes(self, pf):
        """hasResponsibility: subject=Role with assignment verb → PASS."""
        triple = _make_triple(
            subject="Team Emergenza",
            subject_class=OntologyClass.ROLE,
            predicate=OntologyPredicate.HAS_RESPONSIBILITY,
            obj="Piano Emergenza",
            object_class=OntologyClass.PROCEDURE,
            evidence_text=(
                "Il Team Emergenza ha la responsabilità di eseguire il Piano Emergenza."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_accepted(triple, accepted), (
            "hasResponsibility with Role subject and assignment verb should be accepted"
        )
        assert not _is_rejected(triple, rejected)

    def test_has_responsibility_procedure_subject_rejected(self, pf):
        """hasResponsibility: subject=Procedure → REJECTED (PF_RESP_SUBJECT_TYPE)."""
        triple = _make_triple(
            subject="Processo Audit",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.HAS_RESPONSIBILITY,
            obj="Non Conformità",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "Il Processo Audit verifica le Non Conformità nel sistema."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "hasResponsibility with Procedure subject should be rejected (PF_RESP_SUBJECT_TYPE)"
        )
        assert not _is_accepted(triple, accepted)
        code = _rejection_code(triple, rejected)
        assert code == "PF_RESP_SUBJECT_TYPE"

    def test_has_responsibility_policy_subject_rejected(self, pf):
        """hasResponsibility: subject=Policy → REJECTED (PF_RESP_SUBJECT_TYPE)."""
        triple = _make_triple(
            subject="Regolamento SOX",
            subject_class=OntologyClass.POLICY,
            predicate=OntologyPredicate.HAS_RESPONSIBILITY,
            obj="Compito Compliance Audit",
            object_class=OntologyClass.PROCEDURE,
            evidence_text=(
                "Il Regolamento SOX impone audit di conformità annuali."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "hasResponsibility with Policy subject should be rejected (PF_RESP_SUBJECT_TYPE)"
        )
        code = _rejection_code(triple, rejected)
        assert code == "PF_RESP_SUBJECT_TYPE"


# ---------------------------------------------------------------------------
# governedBy
# ---------------------------------------------------------------------------

class TestGovernedBy:
    """Tests for governedBy predicate filtering."""

    def test_governed_by_normative_language_passes(self, pf):
        """governedBy: normative language present → PASS.

        V2 note: compito subjects require confidence >= 0.90 (PF_GOVERNEDBY_COMPITO_HIGH_BAR).
        This triple uses 0.92 to reflect the genuine high-confidence case.
        """
        triple = _make_triple(
            subject="Compito Breach Notification",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.GOVERNED_BY,
            obj="Normativa HIPAA",
            object_class=OntologyClass.POLICY,
            evidence_text=(
                "Il Compito Breach Notification è disciplinato dalla Normativa HIPAA, "
                "che ne prescrive i tempi e i contenuti."
            ),
            confidence=0.92,  # V2: compito subjects require >= 0.90
        )
        accepted, rejected = pf.filter([triple])
        assert _is_accepted(triple, accepted), (
            "governedBy with normative language ('è disciplinato da') should be accepted"
        )
        assert not _is_rejected(triple, rejected)

    def test_governed_by_no_normative_language_rejected(self, pf):
        """governedBy: object is concept, no normative language → REJECTED."""
        triple = _make_triple(
            subject="Policy Password Policy",
            subject_class=OntologyClass.POLICY,
            predicate=OntologyPredicate.GOVERNED_BY,
            obj="Concetto Authentication",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "La Password Policy si basa su principi di autenticazione sicura."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "governedBy with no normative language should be rejected"
        )
        assert not _is_accepted(triple, accepted)

    def test_governed_by_no_evidence_rejected(self, pf):
        """governedBy: no evidence text → REJECTED."""
        triple = _make_triple(
            subject="Procedura X",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.GOVERNED_BY,
            obj="Policy Y",
            object_class=OntologyClass.POLICY,
            evidence_text="",
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "governedBy with empty evidence should be rejected"
        )


# ---------------------------------------------------------------------------
# assessedBy
# ---------------------------------------------------------------------------

class TestAssessedBy:
    """Tests for assessedBy predicate filtering."""

    def test_assessed_by_assessment_cue_passes(self, pf):
        """assessedBy: formal assessment vehicle in object + assessment verb → PASS."""
        triple = _make_triple(
            subject="Skill De-escalation",
            subject_class=OntologyClass.SKILL,
            predicate=OntologyPredicate.ASSESSED_BY,
            obj="Role Play",
            object_class=OntologyClass.PROCEDURE,
            evidence_text=(
                "La Skill De-escalation viene valutata tramite role play con clienti simulati."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_accepted(triple, accepted), (
            "assessedBy with 'role play' object and assessment verb should be accepted"
        )
        assert not _is_rejected(triple, rejected)

    def test_assessed_by_no_assessment_cue_rejected(self, pf):
        """assessedBy: no assessment vehicle → REJECTED (PF_ASSESSEDBY_NO_ASSESS_CUE)."""
        triple = _make_triple(
            subject="Procedura Monitoraggio",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.ASSESSED_BY,
            obj="Punto Critico CCP",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "La Procedura Monitoraggio analizza i Punti Critici CCP nel processo HACCP."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "assessedBy with non-assessment vehicle should be rejected"
        )
        assert not _is_accepted(triple, accepted)
        code = _rejection_code(triple, rejected)
        assert code == "PF_ASSESSEDBY_NO_ASSESS_CUE"

    def test_assessed_by_no_evidence_rejected(self, pf):
        """assessedBy: empty evidence → REJECTED."""
        triple = _make_triple(
            subject="Skill X",
            subject_class=OntologyClass.SKILL,
            predicate=OntologyPredicate.ASSESSED_BY,
            obj="Procedura Y",
            object_class=OntologyClass.PROCEDURE,
            evidence_text="",
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "assessedBy with empty evidence should be rejected"
        )


# ---------------------------------------------------------------------------
# performedBy
# ---------------------------------------------------------------------------

class TestPerformedBy:
    """Tests for performedBy predicate filtering."""

    def test_performed_by_role_in_evidence_passes(self, pf):
        """performedBy: role bound to task in evidence with binding verb → PASS."""
        triple = _make_triple(
            subject="Processo Audit",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.PERFORMED_BY,
            obj="Auditor Interno",
            object_class=OntologyClass.ROLE,
            evidence_text=(
                "Il Processo Audit viene condotto dall'Auditor Interno ogni trimestre."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_accepted(triple, accepted), (
            "performedBy with role in evidence and binding verb should be accepted"
        )
        assert not _is_rejected(triple, rejected)

    def test_performed_by_role_not_in_evidence_rejected(self, pf):
        """performedBy: role NOT co-occurring with task → REJECTED (PF_PERFORMEDBY_NO_ROLE_BINDING)."""
        triple = _make_triple(
            subject="Formazione Sicurezza",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.PERFORMED_BY,
            obj="Responsabile Sicurezza",
            object_class=OntologyClass.ROLE,
            evidence_text=(
                "La formazione sulla sicurezza copre i dispositivi DPI e le procedure di emergenza."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "performedBy with role absent from evidence should be rejected"
        )
        assert not _is_accepted(triple, accepted)
        code = _rejection_code(triple, rejected)
        assert code == "PF_PERFORMEDBY_NO_ROLE_BINDING"


# ---------------------------------------------------------------------------
# prerequisiteOf
# ---------------------------------------------------------------------------

class TestPrerequisiteOf:
    """Tests for prerequisiteOf predicate filtering."""

    def test_prerequisite_forward_keyword_passes(self, pf):
        """prerequisiteOf: forward keyword present → PASS."""
        triple = _make_triple(
            subject="Standard GAAP",
            subject_class=OntologyClass.CONCEPT,
            predicate=OntologyPredicate.PREREQUISITE_OF,
            obj="Principio Revenue Recognition",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "Lo Standard GAAP deve essere padroneggiato prima di affrontare "
                "il Principio Revenue Recognition."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_accepted(triple, accepted), (
            "prerequisiteOf with 'prima di' forward keyword should be accepted"
        )
        assert not _is_rejected(triple, rejected)

    def test_prerequisite_no_directional_keyword_rejected(self, pf):
        """prerequisiteOf: no directional keyword → REJECTED (PF_PREREQ_NO_DIRECTION)."""
        triple = _make_triple(
            subject="Tecnica ABC Analysis",
            subject_class=OntologyClass.CONCEPT,
            predicate=OntologyPredicate.PREREQUISITE_OF,
            obj="Compito Demand Forecasting",
            object_class=OntologyClass.PROCEDURE,
            evidence_text=(
                "Il testo associa ABC analysis all'ottimizzazione dell'inventario."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "prerequisiteOf without directional keyword should be rejected"
        )
        assert not _is_accepted(triple, accepted)
        code = _rejection_code(triple, rejected)
        assert code == "PF_PREREQ_NO_DIRECTION"

    def test_prerequisite_reverse_keyword_only_rejected(self, pf):
        """prerequisiteOf: reverse keyword only → REJECTED (PF_PREREQ_REVERSED)."""
        triple = _make_triple(
            subject="Tecnica MFA",
            subject_class=OntologyClass.CONCEPT,
            predicate=OntologyPredicate.PREREQUISITE_OF,
            obj="Concetto Authentication",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "La Tecnica MFA si basa su concetti di autenticazione di base."
            ),
        )
        accepted, rejected = pf.filter([triple])
        assert _is_rejected(triple, rejected), (
            "prerequisiteOf with reverse-only keyword should be rejected (PF_PREREQ_REVERSED)"
        )
        assert not _is_accepted(triple, accepted)
        code = _rejection_code(triple, rejected)
        assert code == "PF_PREREQ_REVERSED"


# ---------------------------------------------------------------------------
# Strong predicates pass through unfiltered
# ---------------------------------------------------------------------------

class TestStrongPredicatesPassThrough:
    """High-precision predicates must not be regressed by the filter."""

    def test_has_domain_passes_through_unfiltered(self, pf):
        """hasDomain (strong predicate) passes through unfiltered."""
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

    def test_requires_skill_passes_through_unfiltered(self, pf):
        """requiresSkill (strong predicate) passes through unfiltered."""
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
# filter_stats tracking
# ---------------------------------------------------------------------------

class TestFilterStats:
    """Filter stats tracking."""

    def test_filter_stats_tracking_works(self, pf):
        """filter_stats tracks total_accepted and total_rejected counts."""
        triples = [
            # Should pass: usesTool with co-occurrence and operative verb
            _make_triple(
                subject="Procedura Autenticazione",
                subject_class=OntologyClass.PROCEDURE,
                predicate=OntologyPredicate.USES_TOOL,
                obj="Token Hardware",
                object_class=OntologyClass.TOOL,
                evidence_text=(
                    "La Procedura Autenticazione utilizza Token Hardware."
                ),
            ),
            # Should fail: usesTool without co-occurrence
            _make_triple(
                subject="Skill Monitoring",
                subject_class=OntologyClass.SKILL,
                predicate=OntologyPredicate.USES_TOOL,
                obj="Dashboard XYZ",
                object_class=OntologyClass.TOOL,
                evidence_text=(
                    "La Skill Monitoring consente di rilevare anomalie nei sistemi."
                ),
            ),
        ]
        pf.filter(triples)
        stats = pf.filter_stats()
        assert "total_rejected" in stats
        assert "total_accepted" in stats
        assert stats["total_rejected"] >= 1

    def test_multiple_triples_mix_accepted_rejected(self, pf):
        """Batch with mix of valid/invalid triples → correct split."""
        valid = _make_triple(
            subject="Processo Audit",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.PERFORMED_BY,
            obj="Auditor Interno",
            object_class=OntologyClass.ROLE,
            evidence_text=(
                "Il Processo Audit è condotto dall'Auditor Interno."
            ),
        )
        invalid = _make_triple(
            subject="Processo Audit",
            subject_class=OntologyClass.PROCEDURE,
            predicate=OntologyPredicate.HAS_RESPONSIBILITY,
            obj="Non Conformità",
            object_class=OntologyClass.CONCEPT,
            evidence_text=(
                "Il Processo Audit verifica le Non Conformità nel sistema."
            ),
        )
        accepted, rejected = pf.filter([valid, invalid])
        assert _is_accepted(valid, accepted), "Valid performedBy triple should be accepted"
        assert _is_rejected(invalid, rejected), "Invalid hasResponsibility triple should be rejected"

    def test_empty_evidence_span_rejected_for_p0_predicates(self, pf):
        """Empty evidence → all 6 P0 predicates rejected."""
        p0_predicates_with_classes = [
            (OntologyPredicate.USES_TOOL, OntologyClass.PROCEDURE, OntologyClass.TOOL),
            (OntologyPredicate.HAS_RESPONSIBILITY, OntologyClass.PROCEDURE, OntologyClass.PROCEDURE),
            (OntologyPredicate.GOVERNED_BY, OntologyClass.PROCEDURE, OntologyClass.POLICY),
            (OntologyPredicate.ASSESSED_BY, OntologyClass.SKILL, OntologyClass.PROCEDURE),
            (OntologyPredicate.PERFORMED_BY, OntologyClass.PROCEDURE, OntologyClass.ROLE),
            (OntologyPredicate.PREREQUISITE_OF, OntologyClass.CONCEPT, OntologyClass.CONCEPT),
        ]
        triples = [
            _make_triple(
                subject="Entity A",
                subject_class=subj_class,
                predicate=pred,
                obj="Entity B",
                object_class=obj_class,
                evidence_text="",
            )
            for pred, subj_class, obj_class in p0_predicates_with_classes
        ]
        accepted, rejected = pf.filter(triples)
        # All P0 triples with empty evidence should be rejected
        assert len(rejected) == len(p0_predicates_with_classes), (
            f"Expected {len(p0_predicates_with_classes)} rejections, got {len(rejected)}"
        )
        assert len(accepted) == 0
