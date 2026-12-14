"""Tests for relatedTo last-resort predicate demotion logic (WS5 V2 P6).

relatedTo should ONLY be emitted when no more specific predicate applies.
The demotion check rejects relatedTo triples whose (subject_class, object_class)
pair maps to a known specific predicate via SPECIFIC_PREDICATE_MAP.

Two layers of demotion:
1. PredicateQualityFilter._check_relatedto_demotion() — post-filter layer
   Rejection code: PF_RELATEDTO_SPECIFIC_AVAILABLE
2. OntologyMappingClient._demote_relatedto_triples() — post-extraction layer
   Removes relatedTo triples whose class pair matches SPECIFIC_PREDICATE_MAP
"""

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
from vopa.v14.ontology.mapping_client import OntologyMappingClient
from vopa.v14.ontology.predicate_quality_filter import (
    SPECIFIC_PREDICATE_MAP,
    PredicateQualityFilter,
)
from vopa.v14.ontology.schema import EvidenceSpan, OntologyTriple


def _evidence_for(subject: str, obj: str) -> str:
    """Build evidence text containing both entity tokens and a linking keyword."""
    return f"{subject} è correlata a {obj} e viene applicata nel processo"


def _make_related_to_triple(
    subject: str,
    subject_class: OntologyClass,
    obj: str,
    object_class: OntologyClass,
    evidence_text: str | None = None,
    confidence: float = 0.90,
) -> OntologyTriple:
    """Helper: build a relatedTo OntologyTriple for testing.

    If evidence_text is None, auto-generate text containing both entity tokens
    and a linking keyword so co-occurrence + link checks pass, allowing the
    demotion check to be reached.
    """
    if evidence_text is None:
        evidence_text = _evidence_for(subject, obj)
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


def _rejection_code(triple: OntologyTriple, rejected: list[dict]) -> str | None:
    """Return the reason_code for a rejected triple, or None if accepted."""
    for record in rejected:
        t = record.get("triple", {})
        if (
            t.get("subject") == triple.subject
            and t.get("predicate") == triple.predicate.value
            and t.get("object") == triple.object
        ):
            return record.get("reason_code")
    return None


# ---------------------------------------------------------------------------
# Test 1: Procedure + Skill → rejected (should use requiresSkill)
# ---------------------------------------------------------------------------


def test_procedure_skill_demoted_to_requires_skill():
    """Procedure → relatedTo → Skill should be rejected: use requiresSkill."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Procedura di Sicurezza",
        subject_class=OntologyClass.PROCEDURE,
        obj="Skill di Valutazione",
        object_class=OntologyClass.SKILL,
    )
    accepted, rejected = pf.filter([triple])
    assert triple not in accepted
    code = _rejection_code(triple, rejected)
    assert code == "PF_RELATEDTO_SPECIFIC_AVAILABLE"
    detail = next(r["reason_detail"] for r in rejected)
    assert "requiresSkill" in detail


# ---------------------------------------------------------------------------
# Test 2: Procedure + Tool → rejected (should use usesTool)
# ---------------------------------------------------------------------------


def test_procedure_tool_demoted_to_uses_tool():
    """Procedure → relatedTo → Tool should be rejected: use usesTool."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Procedura di Ispezione",
        subject_class=OntologyClass.PROCEDURE,
        obj="Strumento di Misura",
        object_class=OntologyClass.TOOL,
    )
    accepted, rejected = pf.filter([triple])
    assert triple not in accepted
    code = _rejection_code(triple, rejected)
    assert code == "PF_RELATEDTO_SPECIFIC_AVAILABLE"
    detail = next(r["reason_detail"] for r in rejected)
    assert "usesTool" in detail


# ---------------------------------------------------------------------------
# Test 3: Concept + Concept → accepted (no specific predicate available)
# ---------------------------------------------------------------------------


def test_concept_concept_relatedto_accepted():
    """Concept → relatedTo → Concept: no specific predicate, relatedTo is OK."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Concetto A",
        subject_class=OntologyClass.CONCEPT,
        obj="Concetto B",
        object_class=OntologyClass.CONCEPT,
    )
    accepted, rejected = pf.filter([triple])
    assert triple in accepted
    assert _rejection_code(triple, rejected) is None


# ---------------------------------------------------------------------------
# Test 4: Procedure + Concept → accepted (relatedTo OK for generic pairing)
# ---------------------------------------------------------------------------


def test_procedure_concept_relatedto_accepted():
    """Procedure → relatedTo → Concept: no specific predicate, relatedTo is OK."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Procedura di Audit",
        subject_class=OntologyClass.PROCEDURE,
        obj="Concetto di Qualità",
        object_class=OntologyClass.CONCEPT,
    )
    accepted, rejected = pf.filter([triple])
    assert triple in accepted
    assert _rejection_code(triple, rejected) is None


# ---------------------------------------------------------------------------
# Test 5: Role + Policy → rejected (should use governedBy via Concept+Policy)
# Note: Role+Policy is NOT in SPECIFIC_PREDICATE_MAP; only Procedure+Policy
# and Concept+Policy are. So Role+Policy should be accepted.
# ---------------------------------------------------------------------------


def test_role_policy_relatedto_accepted():
    """Role → relatedTo → Policy: not in demotion map, relatedTo is acceptable."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Responsabile Qualità",
        subject_class=OntologyClass.ROLE,
        obj="Policy di Sicurezza",
        object_class=OntologyClass.POLICY,
    )
    accepted, rejected = pf.filter([triple])
    # Role+Policy is not in SPECIFIC_PREDICATE_MAP → should be accepted
    assert triple in accepted
    assert _rejection_code(triple, rejected) is None


# ---------------------------------------------------------------------------
# Test 6: Role + Skill → rejected (should use requiresSkill)
# ---------------------------------------------------------------------------


def test_role_skill_demoted_to_requires_skill():
    """Role → relatedTo → Skill should be rejected: use requiresSkill."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Operatore di Linea",
        subject_class=OntologyClass.ROLE,
        obj="Skill di Analisi",
        object_class=OntologyClass.SKILL,
    )
    accepted, rejected = pf.filter([triple])
    assert triple not in accepted
    code = _rejection_code(triple, rejected)
    assert code == "PF_RELATEDTO_SPECIFIC_AVAILABLE"
    detail = next(r["reason_detail"] for r in rejected)
    assert "requiresSkill" in detail


# ---------------------------------------------------------------------------
# Test 7: Concept + Metric → rejected (should use measuredBy)
# ---------------------------------------------------------------------------


def test_concept_metric_demoted_to_measured_by():
    """Concept → relatedTo → Metric should be rejected: use measuredBy."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Concetto di Performance",
        subject_class=OntologyClass.CONCEPT,
        obj="Metrica KPI",
        object_class=OntologyClass.METRIC,
    )
    accepted, rejected = pf.filter([triple])
    assert triple not in accepted
    code = _rejection_code(triple, rejected)
    assert code == "PF_RELATEDTO_SPECIFIC_AVAILABLE"
    detail = next(r["reason_detail"] for r in rejected)
    assert "measuredBy" in detail


# ---------------------------------------------------------------------------
# Test 8: Role + Procedure → rejected (should use hasResponsibility)
# ---------------------------------------------------------------------------


def test_role_procedure_demoted_to_has_responsibility():
    """Role → relatedTo → Procedure should be rejected: use hasResponsibility."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Manager di Area",
        subject_class=OntologyClass.ROLE,
        obj="Procedura di Approvazione",
        object_class=OntologyClass.PROCEDURE,
    )
    accepted, rejected = pf.filter([triple])
    assert triple not in accepted
    code = _rejection_code(triple, rejected)
    assert code == "PF_RELATEDTO_SPECIFIC_AVAILABLE"
    detail = next(r["reason_detail"] for r in rejected)
    assert "hasResponsibility" in detail


# ---------------------------------------------------------------------------
# Test 9: Skill + Procedure → rejected (should use assessedBy)
# ---------------------------------------------------------------------------


def test_skill_procedure_demoted_to_assessed_by():
    """Skill → relatedTo → Procedure should be rejected: use assessedBy."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Skill di Comunicazione",
        subject_class=OntologyClass.SKILL,
        obj="Procedura di Valutazione",
        object_class=OntologyClass.PROCEDURE,
    )
    accepted, rejected = pf.filter([triple])
    assert triple not in accepted
    code = _rejection_code(triple, rejected)
    assert code == "PF_RELATEDTO_SPECIFIC_AVAILABLE"
    detail = next(r["reason_detail"] for r in rejected)
    assert "assessedBy" in detail


# ---------------------------------------------------------------------------
# Test 10: Standalone _check_relatedto_demotion method test
# ---------------------------------------------------------------------------


def test_check_relatedto_demotion_direct_call():
    """Direct call to _check_relatedto_demotion returns correct code and detail."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Procedura X",
        subject_class=OntologyClass.PROCEDURE,
        obj="Policy Y",
        object_class=OntologyClass.POLICY,
    )
    code, detail = pf._check_relatedto_demotion(triple)
    assert code == "PF_RELATEDTO_SPECIFIC_AVAILABLE"
    assert "governedBy" in detail
    assert "Procedure" in detail
    assert "Policy" in detail


# ---------------------------------------------------------------------------
# Test 11: _check_relatedto_demotion accepts genuinely associative pair
# ---------------------------------------------------------------------------


def test_check_relatedto_demotion_accepts_generic_pair():
    """Direct call: Term+Concept pair not in demotion map → accepted."""
    pf = PredicateQualityFilter()
    triple = _make_related_to_triple(
        subject="Termine Tecnico",
        subject_class=OntologyClass.TERM,
        obj="Concetto Generale",
        object_class=OntologyClass.CONCEPT,
    )
    code, detail = pf._check_relatedto_demotion(triple)
    assert code == ""
    assert detail == ""


# ---------------------------------------------------------------------------
# Test 12: SPECIFIC_PREDICATE_MAP covers all expected class pairs
# ---------------------------------------------------------------------------


def test_specific_predicate_map_contains_expected_keys():
    """SPECIFIC_PREDICATE_MAP must contain the required class-pair entries."""
    required_pairs = [
        ("Procedure", "Skill"),
        ("Role", "Skill"),
        ("Procedure", "Tool"),
        ("Role", "Tool"),
        ("Procedure", "Policy"),
        ("Concept", "Policy"),
        ("Procedure", "Role"),
        ("Skill", "Procedure"),
        ("Concept", "Procedure"),
        ("Procedure", "Metric"),
        ("Concept", "Metric"),
        ("Role", "Procedure"),
        ("Role", "Concept"),
    ]
    for pair in required_pairs:
        assert pair in SPECIFIC_PREDICATE_MAP, (
            f"SPECIFIC_PREDICATE_MAP missing required pair {pair}"
        )


# ===========================================================================
# OntologyMappingClient._demote_relatedto_triples() tests
# Layer 2: post-extraction demotion in mapping_client.py
# ===========================================================================


def _make_triple_any_pred(
    subject: str,
    subject_class: OntologyClass,
    predicate: OntologyPredicate,
    obj: str,
    object_class: OntologyClass,
    evidence_text: str = "some evidence text for testing",
    confidence: float = 0.90,
) -> OntologyTriple:
    """Helper: build an OntologyTriple with any predicate for mapping_client tests."""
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


# ---------------------------------------------------------------------------
# Test 13: _demote_relatedto_triples removes Procedure+Skill relatedTo
# ---------------------------------------------------------------------------


def test_mapping_client_demotes_procedure_skill():
    """_demote_relatedto_triples: Procedure+Skill relatedTo → removed, demoted record returned."""
    triple = _make_triple_any_pred(
        subject="Procedura Analisi",
        subject_class=OntologyClass.PROCEDURE,
        predicate=OntologyPredicate.RELATED_TO,
        obj="Skill Tecnica",
        object_class=OntologyClass.SKILL,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(kept) == 0
    assert len(demoted) == 1
    assert demoted[0]["preferred_predicate"] == "requiresSkill"
    assert "relatedTo" in demoted[0]["reason"]
    assert "requiresSkill" in demoted[0]["reason"]


# ---------------------------------------------------------------------------
# Test 14: _demote_relatedto_triples keeps non-relatedTo triples unchanged
# ---------------------------------------------------------------------------


def test_mapping_client_keeps_non_relatedto():
    """_demote_relatedto_triples: non-relatedTo triple is not touched."""
    triple = _make_triple_any_pred(
        subject="Operatore",
        subject_class=OntologyClass.ROLE,
        predicate=OntologyPredicate.USES_TOOL,
        obj="Strumento CNC",
        object_class=OntologyClass.TOOL,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_2")
    assert len(kept) == 1
    assert kept[0] is triple
    assert len(demoted) == 0


# ---------------------------------------------------------------------------
# Test 15: _demote_relatedto_triples keeps relatedTo for non-mapped class pairs
# ---------------------------------------------------------------------------


def test_mapping_client_keeps_generic_relatedto():
    """_demote_relatedto_triples: Concept+Concept relatedTo — not in map, kept."""
    triple = _make_triple_any_pred(
        subject="Concetto A",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.RELATED_TO,
        obj="Concetto B",
        object_class=OntologyClass.CONCEPT,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_3")
    assert len(kept) == 1
    assert kept[0] is triple
    assert len(demoted) == 0


# ---------------------------------------------------------------------------
# Test 16: _demote_relatedto_triples processes mixed batch correctly
# ---------------------------------------------------------------------------


def test_mapping_client_mixed_batch():
    """_demote_relatedto_triples: mixed batch — demotes where applicable, keeps others."""
    # Should be demoted: Role+Skill relatedTo → requiresSkill
    demotable = _make_triple_any_pred(
        subject="Ruolo Tecnico",
        subject_class=OntologyClass.ROLE,
        predicate=OntologyPredicate.RELATED_TO,
        obj="Skill Operativa",
        object_class=OntologyClass.SKILL,
    )
    # Should be kept: Term+Reference relatedTo (not in map)
    keeper_relatedto = _make_triple_any_pred(
        subject="Termine Definito",
        subject_class=OntologyClass.TERM,
        predicate=OntologyPredicate.RELATED_TO,
        obj="Riferimento Normativo",
        object_class=OntologyClass.REFERENCE,
    )
    # Should be kept: different predicate entirely
    other_pred = _make_triple_any_pred(
        subject="Procedura A",
        subject_class=OntologyClass.PROCEDURE,
        predicate=OntologyPredicate.PART_OF,
        obj="Procedura B",
        object_class=OntologyClass.PROCEDURE,
    )

    kept, demoted = OntologyMappingClient._demote_relatedto_triples(
        [demotable, keeper_relatedto, other_pred], "chunk_4"
    )
    assert len(kept) == 2
    assert keeper_relatedto in kept
    assert other_pred in kept
    assert demotable not in kept
    assert len(demoted) == 1
    assert demoted[0]["subject"] == "Ruolo Tecnico"
    assert demoted[0]["preferred_predicate"] == "requiresSkill"


# ---------------------------------------------------------------------------
# Test 17: _demote_relatedto_triples records include chunk_id and class info
# ---------------------------------------------------------------------------


def test_mapping_client_demoted_record_fields():
    """_demote_relatedto_triples: demoted record contains all required fields."""
    triple = _make_triple_any_pred(
        subject="Concetto di Performance",
        subject_class=OntologyClass.CONCEPT,
        predicate=OntologyPredicate.RELATED_TO,
        obj="Metrica KPI",
        object_class=OntologyClass.METRIC,
    )
    _, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_xyz")
    assert len(demoted) == 1
    record = demoted[0]
    assert record["chunk_id"] == "chunk_xyz"
    assert record["subject"] == "Concetto di Performance"
    assert record["object"] == "Metrica KPI"
    assert record["predicate"] == "relatedTo"
    assert record["subject_class"] == "Concept"
    assert record["object_class"] == "Metric"
    assert record["preferred_predicate"] == "measuredBy"
    assert "reason" in record


# ---------------------------------------------------------------------------
# Test 18: _demote_relatedto_triples handles empty list
# ---------------------------------------------------------------------------


def test_mapping_client_empty_list():
    """_demote_relatedto_triples: empty input → empty outputs."""
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([], "chunk_empty")
    assert kept == []
    assert demoted == []
