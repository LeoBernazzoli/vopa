"""Tests for V2 relatedTo precision rules in predicate_quality_filter.

Covers 2 root-cause categories from the annotation report:
- I: Inference beyond direct evidence (entities not directly linked in text)
- II: Cross-section inference (different sub-topics)

Also tests:
- Co-occurrence requirement (both entity tokens in evidence)
- Proximity-based linking (within 150 chars) as alternative to keyword
- Specific predicate demotion (confidence-adjusted)
- Confidence threshold (0.85 for relatedTo)
"""

import pytest

from vopa.v14.ontology.predicate_quality_filter import PredicateQualityFilter
from vopa.v14.ontology.schema import OntologyTriple, EvidenceSpan
from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate


def _make_triple(
    subject: str,
    subject_class: OntologyClass,
    obj: str,
    object_class: OntologyClass,
    evidence_text: str,
    confidence: float = 0.87,
) -> OntologyTriple:
    return OntologyTriple(
        subject=subject,
        subject_class=subject_class,
        predicate=OntologyPredicate.RELATED_TO,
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


def _rejected_code(triple: OntologyTriple) -> str | None:
    pf = PredicateQualityFilter()
    accepted, rejected = pf.filter([triple])
    if rejected:
        return rejected[0]["reason_code"]
    return None


# ---------------------------------------------------------------------------
# PF_RELATEDTO_NO_COOCCURRENCE: both entity tokens must appear in evidence
# ---------------------------------------------------------------------------

def test_relatedto_missing_subject_token_rejected():
    """Subject token absent from evidence → PF_RELATEDTO_NO_COOCCURRENCE."""
    triple = _make_triple(
        subject="Gestione Qualita",
        subject_class=OntologyClass.CONCEPT,
        obj="Controllo Produzione",
        object_class=OntologyClass.PROCEDURE,
        evidence_text=(
            "Il controllo produzione è fondamentale per le aziende. "
            "I processi devono essere monitorati regolarmente."
        ),
        confidence=0.88,
    )
    code = _rejected_code(triple)
    assert code == "PF_RELATEDTO_NO_COOCCURRENCE", f"Expected NO_COOCCURRENCE, got {code}"


def test_relatedto_missing_object_token_rejected():
    """Object token absent from evidence → PF_RELATEDTO_NO_COOCCURRENCE."""
    triple = _make_triple(
        subject="Analisi Rischio",
        subject_class=OntologyClass.PROCEDURE,
        obj="Valutazione Impatto",
        object_class=OntologyClass.CONCEPT,
        evidence_text=(
            "L'analisi rischio viene eseguita periodicamente. "
            "I risultati vengono documentati nel sistema."
        ),
        confidence=0.88,
    )
    code = _rejected_code(triple)
    assert code == "PF_RELATEDTO_NO_COOCCURRENCE", f"Expected NO_COOCCURRENCE, got {code}"


def test_relatedto_no_evidence_text_rejected():
    """Empty evidence → PF_RELATEDTO_NO_COOCCURRENCE (conservative reject)."""
    triple = _make_triple(
        subject="Formazione Personale",
        subject_class=OntologyClass.PROCEDURE,
        obj="Sviluppo Competenze",
        object_class=OntologyClass.CONCEPT,
        evidence_text="",
        confidence=0.90,
    )
    code = _rejected_code(triple)
    assert code == "PF_RELATEDTO_NO_COOCCURRENCE", f"Expected NO_COOCCURRENCE, got {code}"


# ---------------------------------------------------------------------------
# PF_RELATEDTO_NO_DIRECT_LINK: linking keyword OR proximity required
# ---------------------------------------------------------------------------

def test_relatedto_both_present_no_keyword_no_proximity_rejected():
    """Both entities in evidence but far apart and no linking keyword → reject."""
    # Entities are both present but separated by > 150 chars with no linking keyword
    filler = "x " * 100  # 200 chars of filler
    triple = _make_triple(
        subject="Pianificazione Strategica",
        subject_class=OntologyClass.CONCEPT,
        obj="Monitoraggio Performance",
        object_class=OntologyClass.PROCEDURE,
        evidence_text=(
            f"La pianificazione strategica è importante. {filler}"
            f"Il monitoraggio performance si svolge trimestralmente."
        ),
        confidence=0.88,
    )
    code = _rejected_code(triple)
    assert code == "PF_RELATEDTO_NO_DIRECT_LINK", f"Expected NO_DIRECT_LINK, got {code}"


def test_relatedto_linking_keyword_passes_no_proximity():
    """Both entities in evidence with linking keyword passes even if far apart."""
    filler = "x " * 80  # 160 chars
    triple = _make_triple(
        subject="Sicurezza Informatica",
        subject_class=OntologyClass.CONCEPT,
        obj="Protezione Dati",
        object_class=OntologyClass.CONCEPT,
        evidence_text=(
            f"La sicurezza informatica {filler}è correlata a protezione dati "
            f"secondo le best practice del settore."
        ),
        confidence=0.88,
    )
    pf = PredicateQualityFilter()
    accepted, rejected = pf.filter([triple])
    if rejected:
        code = rejected[0]["reason_code"]
        assert code != "PF_RELATEDTO_NO_DIRECT_LINK", (
            f"Should not reject on NO_DIRECT_LINK when linking keyword present, got {code}"
        )


def test_relatedto_proximity_within_150_chars_passes():
    """Both entities in evidence within 150 chars passes even without linking keyword."""
    triple = _make_triple(
        subject="Audit Interno",
        subject_class=OntologyClass.PROCEDURE,
        obj="Controllo Qualita",
        object_class=OntologyClass.CONCEPT,
        evidence_text=(
            "L'audit interno e il controllo qualita vengono eseguiti "
            "congiuntamente dal team di compliance aziendale ogni trimestre."
        ),
        confidence=0.88,
    )
    pf = PredicateQualityFilter()
    accepted, rejected = pf.filter([triple])
    if rejected:
        code = rejected[0]["reason_code"]
        assert code != "PF_RELATEDTO_NO_DIRECT_LINK", (
            f"Should not reject on NO_DIRECT_LINK when entities within 150 chars, got {code}"
        )


# ---------------------------------------------------------------------------
# PF_RELATEDTO_SPECIFIC_AVAILABLE: more specific predicate applies
# ---------------------------------------------------------------------------

def test_relatedto_specific_predicate_rejects_when_confidence_adjusted_below_threshold():
    """Procedure → Tool class pair should use usesTool; demotes confidence and rejects if low."""
    triple = _make_triple(
        subject="Procedura Analisi",
        subject_class=OntologyClass.PROCEDURE,
        obj="Strumento Analisi",
        object_class=OntologyClass.TOOL,
        evidence_text=(
            "La procedura analisi è correlata allo strumento analisi. "
            "Vengono utilizzati insieme nel processo."
        ),
        confidence=0.88,  # 0.88 - 0.10 = 0.78 < 0.85 threshold → reject
    )
    code = _rejected_code(triple)
    assert code == "PF_RELATEDTO_SPECIFIC_AVAILABLE", (
        f"Expected SPECIFIC_AVAILABLE for Procedure→Tool pair, got {code}"
    )


def test_relatedto_specific_predicate_passes_when_confidence_adjusted_above_threshold():
    """When adjusted confidence (conf - 0.10) >= 0.85, demotion is a warning only."""
    triple = _make_triple(
        subject="Procedura Verifica",
        subject_class=OntologyClass.PROCEDURE,
        obj="Strumento Verifica",
        object_class=OntologyClass.TOOL,
        evidence_text=(
            "La procedura verifica è correlata allo strumento verifica. "
            "Si integra con il processo di controllo."
        ),
        confidence=0.96,  # 0.96 - 0.10 = 0.86 >= 0.85 threshold → passes demotion
    )
    pf = PredicateQualityFilter()
    accepted, rejected = pf.filter([triple])
    if rejected:
        code = rejected[0]["reason_code"]
        assert code != "PF_RELATEDTO_SPECIFIC_AVAILABLE", (
            f"With adjusted confidence 0.86 >= 0.85, demotion should not reject, got {code}"
        )


# ---------------------------------------------------------------------------
# Confidence threshold (0.85 for relatedTo)
# ---------------------------------------------------------------------------

def test_relatedto_confidence_below_082_rejected():
    """relatedTo with confidence < 0.82 must be rejected via PF_LOW_CONFIDENCE."""
    triple = _make_triple(
        subject="Formazione Sicurezza",
        subject_class=OntologyClass.CONCEPT,
        obj="Protezione Lavoratori",
        object_class=OntologyClass.CONCEPT,
        evidence_text=(
            "La formazione sicurezza è correlata a protezione lavoratori "
            "nel contesto delle normative vigenti."
        ),
        confidence=0.80,  # Below 0.82 threshold for relatedTo (V3 lowered from 0.85)
    )
    code = _rejected_code(triple)
    assert code == "PF_LOW_CONFIDENCE", f"Expected PF_LOW_CONFIDENCE, got {code}"


def test_relatedto_confidence_exactly_082_proceeds_to_content_checks():
    """relatedTo with confidence == 0.82 passes the confidence gate (V3 threshold)."""
    triple = _make_triple(
        subject="Gestione Documenti",
        subject_class=OntologyClass.PROCEDURE,
        obj="Archiviazione Dati",
        object_class=OntologyClass.CONCEPT,
        evidence_text=(
            "La gestione documenti è collegata all'archiviazione dati. "
            "I due processi si integrano nel sistema documentale."
        ),
        confidence=0.82,
    )
    pf = PredicateQualityFilter()
    _, rejected = pf.filter([triple])
    if rejected:
        code = rejected[0]["reason_code"]
        assert code != "PF_LOW_CONFIDENCE", (
            f"Confidence 0.85 should not be rejected as PF_LOW_CONFIDENCE, got {code}"
        )


# ---------------------------------------------------------------------------
# Valid relatedTo — must pass through
# ---------------------------------------------------------------------------

def test_relatedto_valid_with_linking_keyword_passes():
    """Valid relatedTo with Italian linking keyword and both entities co-occurring passes."""
    triple = _make_triple(
        subject="Analisi Rischio",
        subject_class=OntologyClass.PROCEDURE,
        obj="Piano Emergenza",
        object_class=OntologyClass.CONCEPT,
        evidence_text=(
            "L'analisi rischio è correlata al piano emergenza. "
            "Entrambi fanno parte del sistema di gestione della sicurezza."
        ),
        confidence=0.88,
    )
    pf = PredicateQualityFilter()
    accepted, rejected = pf.filter([triple])
    assert len(accepted) == 1, f"Expected accepted, got rejected: {rejected}"
    assert len(rejected) == 0


def test_relatedto_valid_with_english_keyword_passes():
    """Valid relatedTo with English linking keyword passes."""
    triple = _make_triple(
        subject="Risk Analysis",
        subject_class=OntologyClass.PROCEDURE,
        obj="Emergency Planning",
        object_class=OntologyClass.CONCEPT,
        evidence_text=(
            "Risk analysis is related to emergency planning. "
            "Both are essential components of safety management."
        ),
        confidence=0.90,
    )
    pf = PredicateQualityFilter()
    accepted, rejected = pf.filter([triple])
    assert len(accepted) == 1, f"Expected accepted, got rejected: {rejected}"
    assert len(rejected) == 0


def test_relatedto_valid_proximity_within_150_chars_passes():
    """Valid relatedTo with entities within 150 chars but no linking keyword passes."""
    triple = _make_triple(
        subject="Manutenzione Preventiva",
        subject_class=OntologyClass.PROCEDURE,
        obj="Affidabilita Impianti",
        object_class=OntologyClass.CONCEPT,
        evidence_text=(
            "La manutenzione preventiva garantisce l'affidabilita impianti "
            "riducendo i tempi di fermo macchina."
        ),
        confidence=0.87,
    )
    pf = PredicateQualityFilter()
    accepted, rejected = pf.filter([triple])
    # Both tokens are within 150 chars of each other → should pass NO_DIRECT_LINK
    if rejected:
        code = rejected[0]["reason_code"]
        assert code != "PF_RELATEDTO_NO_DIRECT_LINK", (
            f"Entities within 150 chars should not fail NO_DIRECT_LINK, got {code}"
        )
