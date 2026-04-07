"""Tests for prerequisiteOf directionality checker.

WS5 P0 remediation: validates that prerequisiteOf triples carry evidence
of directional dependency (A must come BEFORE B).
"""
import pytest
from vopa.v14.ontology.dependency_direction import check_prerequisite_direction
from vopa.v14.ontology.schema import OntologyTriple, EvidenceSpan
from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate


def _make_prereq_triple(evidence_text: str) -> OntologyTriple:
    """Helper: create a prerequisiteOf triple with given evidence."""
    return OntologyTriple(
        subject="Concetto A",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.PREREQUISITE_OF,
        object="Concetto B",
        object_class=OntologyClass.CONCEPT,
        confidence=0.85,
        evidence_span=EvidenceSpan(
            chunk_id="test_chunk",
            start_offset=0,
            end_offset=max(1, len(evidence_text)),
            text_snippet=evidence_text,
        ),
    )


def _make_non_prereq_triple(evidence_text: str) -> OntologyTriple:
    """Helper: create a non-prerequisiteOf triple."""
    return OntologyTriple(
        subject="Concetto A",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.RELATED_TO,
        object="Concetto B",
        object_class=OntologyClass.CONCEPT,
        confidence=0.85,
        evidence_span=EvidenceSpan(
            chunk_id="test_chunk",
            start_offset=0,
            end_offset=max(1, len(evidence_text)),
            text_snippet=evidence_text,
        ),
    )


class TestForwardKeywordsItalian:
    """Forward-direction Italian keywords validate prerequisiteOf."""

    def test_forward_keyword_prerequisito_di(self):
        """Italian 'prerequisito di' → valid forward direction."""
        triple = _make_prereq_triple(
            "La Valutazione Rischi è prerequisito di Piano Emergenza."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""

    def test_forward_keyword_prima_di(self):
        """Italian 'prima di' → valid forward direction."""
        triple = _make_prereq_triple(
            "Prima di eseguire il Compito Audit, occorre completare la Fase Pianificazione."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""

    def test_forward_keyword_propedeutico_a(self):
        """Italian 'propedeutico a' → valid forward direction."""
        triple = _make_prereq_triple(
            "Il Concetto Autenticazione è propedeutico a Tecnica MFA."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""

    def test_forward_keyword_necessario_per(self):
        """Italian 'necessario per' → valid forward direction."""
        triple = _make_prereq_triple(
            "Il modulo base è necessario per il modulo avanzato."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""

    def test_forward_keyword_fondamentale_per(self):
        """Italian 'fondamentale per' → valid forward direction."""
        triple = _make_prereq_triple(
            "La comprensione della rete è fondamentale per il firewall."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""


class TestForwardKeywordsEnglish:
    """Forward-direction English keywords validate prerequisiteOf."""

    def test_forward_keyword_necessary_for_english(self):
        """English 'necessary for' → valid forward direction."""
        triple = _make_prereq_triple(
            "Understanding TCP/IP is necessary for configuring a firewall."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""

    def test_forward_keyword_required_before(self):
        """English 'required before' → valid forward direction."""
        triple = _make_prereq_triple(
            "Module A is required before Module B can be attempted."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""

    def test_forward_keyword_prior_to(self):
        """English 'prior to' → valid forward direction."""
        triple = _make_prereq_triple(
            "Prior to executing the deployment, the build must pass CI."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""


class TestReverseKeywords:
    """Reverse-direction keywords → invalid (PF_PREREQ_REVERSED)."""

    def test_reverse_keyword_dopo(self):
        """Italian 'dopo' alone → invalid (PF_PREREQ_REVERSED)."""
        triple = _make_prereq_triple(
            "Il modulo B si affronta dopo il modulo A."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is False
        assert reason == "PF_PREREQ_REVERSED"

    def test_reverse_keyword_based_on(self):
        """English 'based on' alone → invalid (PF_PREREQ_REVERSED)."""
        triple = _make_prereq_triple(
            "Feature Engineering is based on Machine Learning foundations."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is False
        assert reason == "PF_PREREQ_REVERSED"

    def test_reverse_keyword_si_basa_su(self):
        """Italian 'si basa su' alone → invalid (PF_PREREQ_REVERSED)."""
        triple = _make_prereq_triple(
            "Il modulo MFA si basa su concetti di autenticazione."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is False
        assert reason == "PF_PREREQ_REVERSED"


class TestNoDirectionalKeywords:
    """Missing directional language → invalid (PF_PREREQ_NO_DIRECTION)."""

    def test_no_directional_keywords(self):
        """Co-mention without direction keyword → PF_PREREQ_NO_DIRECTION."""
        triple = _make_prereq_triple(
            "Il modulo copre sicurezza e igiene."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is False
        assert reason == "PF_PREREQ_NO_DIRECTION"

    def test_empty_evidence_text(self):
        """Empty evidence text → invalid (PF_PREREQ_NO_DIRECTION)."""
        triple = _make_prereq_triple("")
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is False
        assert reason == "PF_PREREQ_NO_DIRECTION"


class TestBothDirections:
    """Both forward and reverse keywords → forward wins (valid)."""

    def test_both_forward_and_reverse_forward_wins(self):
        """Both forward and reverse → forward takes precedence → valid."""
        triple = _make_prereq_triple(
            "Prima di usare MFA, si basa su autenticazione di base."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""


class TestNonPrerequisitePredicate:
    """Non-prerequisiteOf predicates always pass the direction check."""

    def test_non_prerequisite_predicate_always_valid(self):
        """relatedTo triple → always valid (check is only for prerequisiteOf)."""
        triple = _make_non_prereq_triple(
            "Sicurezza e igiene sono concetti correlati."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""

    def test_related_to_with_reverse_language_still_valid(self):
        """Non-prerequisiteOf predicate with reverse language → still valid (not checked)."""
        triple = _make_non_prereq_triple(
            "Il modulo B viene dopo il modulo A."
        )
        is_valid, reason = check_prerequisite_direction(triple)
        assert is_valid is True
        assert reason == ""
