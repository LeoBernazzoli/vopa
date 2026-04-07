"""Tests for V3 relatedTo selective demotion in mapping_client.

V3 makes demotion conditional: only demote at confidence >= 0.90.
Below that, keep the triple for PredicateQualityFilter to decide.
"""

import pytest

from vopa.v14.ontology.mapping_client import (
    OntologyMappingClient,
    HIGH_CONFIDENCE_DEMOTION_THRESHOLD,
)
from vopa.v14.ontology.predicate_quality_filter import SPECIFIC_PREDICATE_MAP
from vopa.v14.ontology.schema import OntologyTriple, EvidenceSpan
from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate


def _make_related_triple(
    subject: str,
    subject_class: OntologyClass,
    obj: str,
    object_class: OntologyClass,
    confidence: float = 0.90,
) -> OntologyTriple:
    evidence = f"{subject} è correlato a {obj} nel contesto aziendale"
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
            end_offset=len(evidence),
            text_snippet=evidence,
        ),
    )


# -------------------------------------------------------------------
# High confidence (>= 0.90) → still demoted
# -------------------------------------------------------------------

def test_demotion_procedure_skill_high_confidence():
    """Procedure→Skill at confidence 0.90 → demoted to requiresSkill."""
    triple = _make_related_triple(
        "Analisi HACCP", OntologyClass.PROCEDURE,
        "Problem Solving", OntologyClass.SKILL,
        confidence=0.90,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(demoted) == 1
    assert demoted[0]["preferred_predicate"] == "requiresSkill"
    assert len(kept) == 0


def test_demotion_procedure_tool_high_confidence():
    """Procedure→Tool at confidence 0.92 → demoted to usesTool."""
    triple = _make_related_triple(
        "Audit Processo", OntologyClass.PROCEDURE,
        "Checklist Audit", OntologyClass.TOOL,
        confidence=0.92,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(demoted) == 1
    assert demoted[0]["preferred_predicate"] == "usesTool"


def test_demotion_procedure_role_high_confidence():
    """Procedure→Role at confidence 0.95 → demoted to performedBy."""
    triple = _make_related_triple(
        "Controllo Qualita", OntologyClass.PROCEDURE,
        "Responsabile QA", OntologyClass.ROLE,
        confidence=0.95,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(demoted) == 1
    assert demoted[0]["preferred_predicate"] == "performedBy"


# -------------------------------------------------------------------
# Low confidence (< 0.90) → kept for filter
# -------------------------------------------------------------------

def test_kept_procedure_skill_low_confidence():
    """Procedure→Skill at confidence 0.85 → kept (not demoted)."""
    triple = _make_related_triple(
        "Analisi HACCP", OntologyClass.PROCEDURE,
        "Problem Solving", OntologyClass.SKILL,
        confidence=0.85,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(kept) == 1
    assert len(demoted) == 0


def test_kept_procedure_tool_low_confidence():
    """Procedure→Tool at confidence 0.87 → kept."""
    triple = _make_related_triple(
        "Audit Processo", OntologyClass.PROCEDURE,
        "Checklist Audit", OntologyClass.TOOL,
        confidence=0.87,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(kept) == 1
    assert len(demoted) == 0


def test_kept_procedure_role_low_confidence():
    """Procedure→Role at confidence 0.89 → kept."""
    triple = _make_related_triple(
        "Controllo Qualita", OntologyClass.PROCEDURE,
        "Responsabile QA", OntologyClass.ROLE,
        confidence=0.89,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(kept) == 1
    assert len(demoted) == 0


# -------------------------------------------------------------------
# No class-pair match → always kept
# -------------------------------------------------------------------

def test_kept_concept_concept_any_confidence():
    """Concept→Concept not in SPECIFIC_PREDICATE_MAP → always kept."""
    triple = _make_related_triple(
        "Sicurezza Dati", OntologyClass.CONCEPT,
        "Privacy GDPR", OntologyClass.CONCEPT,
        confidence=0.95,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(kept) == 1
    assert len(demoted) == 0


def test_kept_skill_skill_any_confidence():
    """Skill→Skill not in SPECIFIC_PREDICATE_MAP → always kept."""
    triple = _make_related_triple(
        "Leadership", OntologyClass.SKILL,
        "Comunicazione", OntologyClass.SKILL,
        confidence=0.92,
    )
    kept, demoted = OntologyMappingClient._demote_relatedto_triples([triple], "chunk_1")
    assert len(kept) == 1
    assert len(demoted) == 0
