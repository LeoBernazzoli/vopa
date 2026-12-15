"""Tests for V3 performedBy recall recovery — active-voice Italian verb support.

V3 adds PERFORMED_BY_ACTIVE_VERBS_IT with 100-char proximity window to allow
active-voice constructions like "il responsabile gestisce la procedura".
"""

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
from vopa.v14.ontology.predicate_quality_filter import (
    PredicateQualityFilter,
)
from vopa.v14.ontology.schema import EvidenceSpan, OntologyTriple


def _make_performedby_triple(
    subject: str,
    obj: str,
    evidence_text: str,
    confidence: float = 0.85,
) -> OntologyTriple:
    return OntologyTriple(
        subject=subject,
        subject_class=OntologyClass.PROCEDURE,
        predicate=OntologyPredicate.PERFORMED_BY,
        object=obj,
        object_class=OntologyClass.ROLE,
        confidence=confidence,
        evidence_span=EvidenceSpan(
            chunk_id="test_chunk",
            start_offset=0,
            end_offset=max(1, len(evidence_text)),
            text_snippet=evidence_text,
        ),
    )


def _rejected_code(triple: OntologyTriple) -> str | None:
    pf = PredicateQualityFilter()
    accepted, rejected = pf.filter([triple])
    if rejected:
        return rejected[0]["reason_code"]
    return None


# ---------------------------------------------------------------------------
# Active voice verbs that now pass (5 tests)
# ---------------------------------------------------------------------------


def test_active_gestisce_accepted():
    """Active voice 'gestisce' with role in proximity accepted."""
    triple = _make_performedby_triple(
        "Procedura HACCP",
        "Responsabile Qualita",
        "il responsabile qualità gestisce la procedura haccp secondo le linee guida",
    )
    assert _rejected_code(triple) is None


def test_active_esegue_accepted():
    triple = _make_performedby_triple(
        "Audit Interno",
        "Team Qualita",
        "il team qualità esegue l'audit interno con cadenza trimestrale",
    )
    assert _rejected_code(triple) is None


def test_active_conduce_accepted():
    triple = _make_performedby_triple(
        "Formazione Sicurezza",
        "Responsabile Formazione",
        "il responsabile formazione conduce la formazione sulla sicurezza del personale",
    )
    assert _rejected_code(triple) is None


def test_active_coordina_accepted():
    triple = _make_performedby_triple(
        "Piano Emergenza",
        "Coordinatore Sicurezza",
        "il coordinatore sicurezza coordina il piano di emergenza aziendale",
    )
    assert _rejected_code(triple) is None


def test_active_supervisiona_accepted():
    triple = _make_performedby_triple(
        "Controllo Qualita",
        "Direttore Stabilimento",
        "il direttore stabilimento supervisiona il controllo qualità della produzione",
    )
    assert _rejected_code(triple) is None


# ---------------------------------------------------------------------------
# Active verb but role >100 chars away (3 tests)
# ---------------------------------------------------------------------------


def test_active_verb_role_too_far_rejected():
    """Active verb found but role token > 100 chars away still rejected."""
    filler = "x" * 120
    triple = _make_performedby_triple(
        "Procedura HACCP",
        "Responsabile Qualita",
        f"il responsabile qualità ha diverse competenze {filler} gestisce la procedural",
    )
    assert _rejected_code(triple) == "PF_PERFORMEDBY_NO_ROLE_BINDING"


def test_active_verb_role_far_esegue_rejected():
    # Role "Capo Struttura" tokens ("capo", "stru" — "stru" is <4 chars excluded,
    # "capo" is 4 chars) appear only at the start; verb "esegue" appears 120+ chars later.
    # "stru" < 4 chars is excluded; "capo" must be >100 chars from "esegue".
    filler = "m " * 60  # 120 chars of neutral noise
    triple = _make_performedby_triple(
        "Verifica Finale",
        "Capo Struttura",
        f"il capo struttura ha competenze {filler} esegue la verifica del processo",
    )
    assert _rejected_code(triple) == "PF_PERFORMEDBY_NO_ROLE_BINDING"


def test_active_verb_role_far_conduce_rejected():
    filler = "procedura di verifica e controllo " * 5
    triple = _make_performedby_triple(
        "Revisione Processo",
        "Capo Reparto",
        f"il capo reparto inizia la giornata con {filler} conduce la revisione del processo",
    )
    assert _rejected_code(triple) == "PF_PERFORMEDBY_NO_ROLE_BINDING"


# ---------------------------------------------------------------------------
# Passive binding still works — regression (2 tests)
# ---------------------------------------------------------------------------


def test_passive_eseguito_da_still_accepted():
    """Passive voice 'è eseguito da' still works (regression)."""
    triple = _make_performedby_triple(
        "Controllo CCP",
        "Operatore Linea",
        "il controllo ccp è eseguito da operatore linea durante ogni turno",
    )
    assert _rejected_code(triple) is None


def test_passive_svolto_da_still_accepted():
    triple = _make_performedby_triple(
        "Monitoraggio",
        "Tecnico Laboratorio",
        "il monitoraggio viene svolto da tecnico laboratorio con strumenti calibrati",
    )
    assert _rejected_code(triple) is None


# ---------------------------------------------------------------------------
# Role not in evidence (2 tests)
# ---------------------------------------------------------------------------


def test_role_not_in_evidence_rejected():
    """Role name absent from evidence PF_PERFORMEDBY_NO_ROLE_BINDING."""
    triple = _make_performedby_triple(
        "Procedura HACCP",
        "Responsabile Qualita",
        "la procedura haccp viene eseguita secondo le linee guida operative",
    )
    assert _rejected_code(triple) == "PF_PERFORMEDBY_NO_ROLE_BINDING"


def test_role_completely_absent_rejected():
    triple = _make_performedby_triple(
        "Audit Interno",
        "Revisore Esterno",
        "l'audit interno verifica la conformità dei processi aziendali",
    )
    assert _rejected_code(triple) == "PF_PERFORMEDBY_NO_ROLE_BINDING"


# ---------------------------------------------------------------------------
# Empty evidence (2 tests)
# ---------------------------------------------------------------------------


def test_empty_evidence_rejected():
    triple = _make_performedby_triple("Procedura", "Ruolo", "", confidence=0.90)
    assert _rejected_code(triple) == "PF_PERFORMEDBY_NO_ROLE_BINDING"


def test_none_snippet_rejected():
    triple = OntologyTriple(
        subject="Procedura",
        subject_class=OntologyClass.PROCEDURE,
        predicate=OntologyPredicate.PERFORMED_BY,
        object="Ruolo",
        object_class=OntologyClass.ROLE,
        confidence=0.90,
        evidence_span=EvidenceSpan(chunk_id="c", start_offset=0, end_offset=1, text_snippet=""),
    )
    assert _rejected_code(triple) == "PF_PERFORMEDBY_NO_ROLE_BINDING"


# ---------------------------------------------------------------------------
# Low confidence (2 tests)
# ---------------------------------------------------------------------------


def test_low_confidence_rejected():
    triple = _make_performedby_triple(
        "Procedura HACCP",
        "Responsabile",
        "il responsabile gestisce la procedura haccp",
        confidence=0.79,
    )
    assert _rejected_code(triple) == "PF_LOW_CONFIDENCE"


def test_confidence_at_threshold_accepted():
    triple = _make_performedby_triple(
        "Procedura HACCP",
        "Responsabile",
        "il responsabile gestisce la procedura haccp",
        confidence=0.80,
    )
    assert _rejected_code(triple) is None


# ---------------------------------------------------------------------------
# Filter stats (2 tests)
# ---------------------------------------------------------------------------


def test_filter_stats_mixed_batch():
    """Filter stats correctly count accepted and rejected in mixed batch."""
    pf = PredicateQualityFilter()
    triples = [
        _make_performedby_triple("Proc A", "Responsabile", "il responsabile gestisce la proc a"),
        _make_performedby_triple(
            "Proc B", "Team Ignoto", "la proc b viene eseguita senza indicazione del ruolo"
        ),
    ]
    accepted, rejected = pf.filter(triples)
    stats = pf.filter_stats()
    assert stats["total_in"] == 2
    assert stats["total_accepted"] == 1
    assert stats["total_rejected"] == 1


def test_filter_stats_all_accepted():
    pf = PredicateQualityFilter()
    triples = [
        _make_performedby_triple(
            "Proc A", "Responsabile Qualita", "il responsabile qualità gestisce la proc a"
        ),
        _make_performedby_triple(
            "Proc B",
            "Operatore Esperto",
            "la proc b viene eseguito da operatore esperto con strumenti calibrati",
        ),
    ]
    accepted, rejected = pf.filter(triples)
    stats = pf.filter_stats()
    assert stats["total_accepted"] == 2
    assert stats["total_rejected"] == 0
