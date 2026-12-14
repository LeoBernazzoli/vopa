"""Tests for V3 relatedTo recall recovery — new keywords, wider proximity, lower threshold.

V3 changes:
- Confidence threshold: 0.85 → 0.82
- 8 new Italian link keywords added
- Proximity window: 150 → 200 chars
"""

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
from vopa.v14.ontology.predicate_quality_filter import PredicateQualityFilter
from vopa.v14.ontology.schema import EvidenceSpan, OntologyTriple


def _make_relatedto_triple(
    subject: str,
    obj: str,
    evidence_text: str,
    confidence: float = 0.84,
    subject_class: OntologyClass = OntologyClass.CONCEPT,
    object_class: OntologyClass = OntologyClass.CONCEPT,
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
# 5 new linking keywords pass
# ---------------------------------------------------------------------------


def test_si_integrano_keyword_accepted():
    triple = _make_relatedto_triple(
        "Gestione Qualita",
        "Controllo Processo",
        "la gestione qualità e il controllo processo si integrano per garantire standard elevati",
    )
    assert _rejected_code(triple) is None


def test_si_completano_keyword_accepted():
    triple = _make_relatedto_triple(
        "Formazione Teorica",
        "Pratica Operativa",
        "la formazione teorica e la pratica operativa si completano nel percorso didattico",
    )
    assert _rejected_code(triple) is None


def test_sono_complementari_keyword_accepted():
    triple = _make_relatedto_triple(
        "Analisi Rischio",
        "Piano Mitigazione",
        "l'analisi del rischio e il piano di mitigazione sono complementari nella gestione aziendale",
    )
    assert _rejected_code(triple) is None


def test_interagiscono_con_keyword_accepted():
    triple = _make_relatedto_triple(
        "Sistema Qualita",
        "Gestione Documentale",
        "il sistema qualità e la gestione documentale interagiscono con i processi aziendali",
    )
    assert _rejected_code(triple) is None


def test_ha_un_impatto_su_keyword_accepted():
    triple = _make_relatedto_triple(
        "Politica Ambientale",
        "Processo Produttivo",
        "la politica ambientale ha un impatto su il processo produttivo e la conformità normativa",
    )
    assert _rejected_code(triple) is None


# ---------------------------------------------------------------------------
# 3 proximity 200-char passes (was >150)
# ---------------------------------------------------------------------------


def test_proximity_160_chars_now_accepted():
    """Entities 160 chars apart — was rejected at 150, now accepted at 200."""
    subject = "Sicurezza Alimentare"
    obj = "Controllo Qualita"
    filler = "a " * 60  # ~120 chars of filler
    evidence = f"la sicurezza alimentare richiede attenzione {filler} il controllo qualità verifica"
    triple = _make_relatedto_triple(subject, obj, evidence)
    assert _rejected_code(triple) is None


def test_proximity_190_chars_accepted():
    """Entities 190 chars apart — within new 200-char window."""
    subject = "Gestione Rischio"
    obj = "Piano Continuita"
    filler = "procedura di verifica " * 7  # ~154 chars
    evidence = (
        f"la gestione rischio è fondamentale {filler} il piano continuità deve essere aggiornato"
    )
    triple = _make_relatedto_triple(subject, obj, evidence)
    assert _rejected_code(triple) is None


def test_proximity_210_chars_rejected():
    """Entities 210 chars apart — exceeds even new 200-char window."""
    subject = "Audit Interno"
    obj = "Revisione Esterna"
    filler = "x" * 200
    evidence = f"l'audit interno necessita di {filler} la revisione esterna conferma i risultati"
    triple = _make_relatedto_triple(subject, obj, evidence)
    assert _rejected_code(triple) == "PF_RELATEDTO_NO_DIRECT_LINK"


# ---------------------------------------------------------------------------
# 2 old keywords still work (regression)
# ---------------------------------------------------------------------------


def test_old_keyword_correlato_still_works():
    triple = _make_relatedto_triple(
        "Sistema HACCP",
        "Sicurezza Alimentare",
        "il sistema haccp è correlato a la sicurezza alimentare nelle aziende",
    )
    assert _rejected_code(triple) is None


def test_old_keyword_collegato_still_works():
    triple = _make_relatedto_triple(
        "Formazione Personale",
        "Qualita Servizio",
        "la formazione personale è collegata a la qualità del servizio offerto",
    )
    assert _rejected_code(triple) is None


# ---------------------------------------------------------------------------
# 2 confidence boundary
# ---------------------------------------------------------------------------


def test_confidence_082_accepted():
    """Confidence 0.82 — exactly at new threshold → accepted."""
    triple = _make_relatedto_triple(
        "Sistema HACCP",
        "Sicurezza Alimentare",
        "il sistema haccp è correlato a la sicurezza alimentare",
        confidence=0.82,
    )
    assert _rejected_code(triple) is None


def test_confidence_081_rejected():
    """Confidence 0.81 — below new threshold → PF_LOW_CONFIDENCE."""
    triple = _make_relatedto_triple(
        "Sistema HACCP",
        "Sicurezza Alimentare",
        "il sistema haccp è correlato a la sicurezza alimentare",
        confidence=0.81,
    )
    assert _rejected_code(triple) == "PF_LOW_CONFIDENCE"


# ---------------------------------------------------------------------------
# 4 missing entity tokens rejected (co-occurrence unchanged)
# ---------------------------------------------------------------------------


def test_subject_token_missing_rejected():
    triple = _make_relatedto_triple(
        "Gestione Qualita",
        "Controllo Processo",
        "il controllo processo è fondamentale per gli standard aziendali",
    )
    assert _rejected_code(triple) == "PF_RELATEDTO_NO_COOCCURRENCE"


def test_object_token_missing_rejected():
    triple = _make_relatedto_triple(
        "Gestione Qualita",
        "Controllo Processo",
        "la gestione qualità richiede attenzione costante agli standard",
    )
    assert _rejected_code(triple) == "PF_RELATEDTO_NO_COOCCURRENCE"


def test_both_tokens_missing_rejected():
    triple = _make_relatedto_triple(
        "Gestione Qualita",
        "Controllo Processo",
        "gli standard aziendali richiedono conformità normativa costante",
    )
    assert _rejected_code(triple) == "PF_RELATEDTO_NO_COOCCURRENCE"


def test_empty_evidence_rejected():
    triple = _make_relatedto_triple("Gestione Qualita", "Controllo Processo", "")
    assert _rejected_code(triple) == "PF_RELATEDTO_NO_COOCCURRENCE"


# ---------------------------------------------------------------------------
# 4 combined end-to-end
# ---------------------------------------------------------------------------


def test_new_keyword_with_low_confidence_rejected():
    """New keyword present but confidence below 0.82 → PF_LOW_CONFIDENCE."""
    triple = _make_relatedto_triple(
        "Sistema Qualita",
        "Gestione Documentale",
        "il sistema qualità e la gestione documentale si integrano",
        confidence=0.80,
    )
    assert _rejected_code(triple) == "PF_LOW_CONFIDENCE"


def test_proximity_with_new_threshold_accepted():
    """Proximity within 200 chars + confidence 0.82 → accepted."""
    subject = "Piano Formazione"
    obj = "Valutazione Competenze"
    filler = "a " * 50  # ~100 chars
    evidence = (
        f"il piano formazione è importante {filler} e la valutazione competenze misura i risultati"
    )
    triple = _make_relatedto_triple(subject, obj, evidence, confidence=0.82)
    assert _rejected_code(triple) is None


def test_influenza_keyword_accepted():
    """New keyword 'influenza' with both tokens → accepted."""
    triple = _make_relatedto_triple(
        "Clima Organizzativo",
        "Produttivita Aziendale",
        "il clima organizzativo influenza la produttività aziendale in modo significativo",
    )
    assert _rejected_code(triple) is None


def test_coesiste_con_keyword_accepted():
    """New keyword 'coesiste con' with both tokens → accepted."""
    triple = _make_relatedto_triple(
        "Lavoro Agile",
        "Presenza Ufficio",
        "il lavoro agile coesiste con la presenza in ufficio nel modello ibrido",
    )
    assert _rejected_code(triple) is None
