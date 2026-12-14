"""Tests for PredicateVerifier — two-stage LLM verification for borderline triples.

Tests:
- High confidence (>= 0.90) skips verification → accepted
- Low confidence (< 0.80) skips verification → accepted
- Non-verified predicate → skips verification → accepted
- Borderline triple verified by LLM → accepted on YES
- Borderline triple verified by LLM → rejected on NO
- No LLM → all triples pass through
- LLM error → accept (conservative)
- Stats tracking (totals, skipped, verified)
- Parallel execution for multiple borderline triples
- reset_stats() clears counters
- verify_triples returns correct (accepted, rejected) split
- Stats skipped_non_verified_predicate counts correctly when no LLM
"""

from unittest.mock import MagicMock

from vopa.v14.ontology.constants import OntologyClass, OntologyPredicate
from vopa.v14.ontology.predicate_verifier import (
    VERIFIED_PREDICATES,
    VERIFY_MAX_CONFIDENCE,
    VERIFY_MIN_CONFIDENCE,
    PredicateVerifier,
)
from vopa.v14.ontology.schema import EvidenceSpan, OntologyTriple

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_evidence(
    snippet: str = "Il processo HACCP è regolato dalla normativa europea.",
) -> EvidenceSpan:
    return EvidenceSpan(
        chunk_id="chunk-001",
        start_offset=0,
        end_offset=len(snippet),
        text_snippet=snippet,
    )


def _make_triple(
    predicate: OntologyPredicate = OntologyPredicate.GOVERNED_BY,
    confidence: float = 0.85,
    subject: str = "Procedura HACCP",
    obj: str = "Normativa CE",
    subject_class: OntologyClass = OntologyClass.PROCEDURE,
    object_class: OntologyClass = OntologyClass.POLICY,
    snippet: str = "La procedura HACCP è regolata dalla normativa CE.",
) -> OntologyTriple:
    return OntologyTriple(
        subject=subject,
        subject_class=subject_class,
        predicate=predicate,
        object=obj,
        object_class=object_class,
        confidence=confidence,
        evidence_span=_make_evidence(snippet),
    )


def _make_llm(
    response: str = "YES — the evidence directly supports this relationship.",
) -> MagicMock:
    llm = MagicMock()
    llm.generate.return_value = response
    return llm


# ---------------------------------------------------------------------------
# 1. High confidence skips verification → accepted without LLM call
# ---------------------------------------------------------------------------


def test_high_confidence_skips_verification():
    llm = _make_llm()
    verifier = PredicateVerifier(llm=llm)

    triple = _make_triple(
        predicate=OntologyPredicate.GOVERNED_BY,
        confidence=VERIFY_MAX_CONFIDENCE,  # Exactly at threshold — above, not borderline
    )

    accepted, rejected = verifier.verify_triples([triple])

    assert len(accepted) == 1
    assert len(rejected) == 0
    llm.generate.assert_not_called()
    assert verifier.stats["skipped_high_confidence"] == 1


def test_above_max_confidence_skips():
    llm = _make_llm()
    verifier = PredicateVerifier(llm=llm)

    triple = _make_triple(confidence=0.95)
    accepted, rejected = verifier.verify_triples([triple])

    assert len(accepted) == 1
    assert len(rejected) == 0
    llm.generate.assert_not_called()


# ---------------------------------------------------------------------------
# 2. Low confidence skips verification → accepted (already in filter range)
# ---------------------------------------------------------------------------


def test_low_confidence_skips_verification():
    llm = _make_llm()
    verifier = PredicateVerifier(llm=llm)

    # Below VERIFY_MIN_CONFIDENCE — already rejected by PredicateQualityFilter
    # but if it slips through, verifier accepts conservatively
    triple = _make_triple(confidence=VERIFY_MIN_CONFIDENCE - 0.01)

    accepted, rejected = verifier.verify_triples([triple])

    assert len(accepted) == 1
    assert len(rejected) == 0
    llm.generate.assert_not_called()
    assert verifier.stats["skipped_low_confidence"] == 1


# ---------------------------------------------------------------------------
# 3. Non-verified predicate skips LLM → accepted unchanged
# ---------------------------------------------------------------------------


def test_non_verified_predicate_skips():
    llm = _make_llm()
    verifier = PredicateVerifier(llm=llm)

    # USES_TOOL is not in VERIFIED_PREDICATES
    triple = _make_triple(
        predicate=OntologyPredicate.USES_TOOL,
        confidence=0.85,  # In borderline range
        subject_class=OntologyClass.PROCEDURE,
        object_class=OntologyClass.TOOL,
    )

    accepted, rejected = verifier.verify_triples([triple])

    assert len(accepted) == 1
    assert len(rejected) == 0
    llm.generate.assert_not_called()
    assert verifier.stats["skipped_non_verified_predicate"] == 1


def test_prerequisite_of_not_verified():
    """PREREQUISITE_OF is not in VERIFIED_PREDICATES — should pass through."""
    llm = _make_llm()
    verifier = PredicateVerifier(llm=llm)

    triple = _make_triple(
        predicate=OntologyPredicate.PREREQUISITE_OF,
        confidence=0.85,
        subject_class=OntologyClass.CONCEPT,
        object_class=OntologyClass.CONCEPT,
    )
    accepted, rejected = verifier.verify_triples([triple])

    assert len(accepted) == 1
    assert len(rejected) == 0
    llm.generate.assert_not_called()


# ---------------------------------------------------------------------------
# 4. Borderline triple gets verified — LLM returns YES → accepted
# ---------------------------------------------------------------------------


def test_borderline_triple_verified_accepted():
    llm = _make_llm("YES — the evidence directly supports governedBy.")
    verifier = PredicateVerifier(llm=llm)

    triple = _make_triple(confidence=0.85)  # In [0.80, 0.90) range

    accepted, rejected = verifier.verify_triples([triple])

    assert len(accepted) == 1
    assert len(rejected) == 0
    llm.generate.assert_called_once()
    assert verifier.stats["verified_accepted"] == 1
    assert verifier.stats["verified_rejected"] == 0


# ---------------------------------------------------------------------------
# 5. Borderline triple verified — LLM returns NO → rejected
# ---------------------------------------------------------------------------


def test_borderline_triple_verified_rejected():
    llm = _make_llm("NO — the evidence does not directly support this relationship.")
    verifier = PredicateVerifier(llm=llm)

    triple = _make_triple(confidence=0.85)

    accepted, rejected = verifier.verify_triples([triple])

    assert len(accepted) == 0
    assert len(rejected) == 1
    llm.generate.assert_called_once()
    assert verifier.stats["verified_rejected"] == 1
    assert verifier.stats["verified_accepted"] == 0


# ---------------------------------------------------------------------------
# 6. No LLM → all triples pass through unchanged
# ---------------------------------------------------------------------------


def test_no_llm_pass_through():
    verifier = PredicateVerifier(llm=None)

    triples = [
        _make_triple(predicate=OntologyPredicate.GOVERNED_BY, confidence=0.85),
        _make_triple(
            predicate=OntologyPredicate.RELATED_TO,
            confidence=0.83,
            subject_class=OntologyClass.CONCEPT,
            object_class=OntologyClass.CONCEPT,
        ),
    ]

    accepted, rejected = verifier.verify_triples(triples)

    assert len(accepted) == 2
    assert len(rejected) == 0


def test_no_llm_stats_count_as_skipped():
    verifier = PredicateVerifier(llm=None)

    triples = [_make_triple(confidence=0.85), _make_triple(confidence=0.85)]
    verifier.verify_triples(triples)

    assert verifier.stats["total_input"] == 2
    # All counted as skipped_non_verified_predicate when no LLM
    assert verifier.stats["skipped_non_verified_predicate"] == 2


# ---------------------------------------------------------------------------
# 7. LLM error → accept (conservative)
# ---------------------------------------------------------------------------


def test_llm_error_accepts_conservatively():
    llm = MagicMock()
    llm.generate.side_effect = RuntimeError("API timeout")
    verifier = PredicateVerifier(llm=llm)

    triple = _make_triple(confidence=0.85)

    accepted, rejected = verifier.verify_triples([triple])

    assert len(accepted) == 1
    assert len(rejected) == 0
    assert verifier.stats["verified_accepted"] == 1


# ---------------------------------------------------------------------------
# 8. Stats tracking
# ---------------------------------------------------------------------------


def test_stats_tracking_mixed_triples():
    llm = _make_llm("YES — supported.")
    verifier = PredicateVerifier(llm=llm)

    triples = [
        _make_triple(predicate=OntologyPredicate.GOVERNED_BY, confidence=0.95),  # high → skip
        _make_triple(predicate=OntologyPredicate.GOVERNED_BY, confidence=0.79),  # low → skip
        _make_triple(
            predicate=OntologyPredicate.USES_TOOL,
            confidence=0.85,  # non-verified pred
            subject_class=OntologyClass.PROCEDURE,
            object_class=OntologyClass.TOOL,
        ),
        _make_triple(
            predicate=OntologyPredicate.GOVERNED_BY, confidence=0.85
        ),  # borderline → verify
    ]

    accepted, rejected = verifier.verify_triples(triples)

    stats = verifier.stats
    assert stats["total_input"] == 4
    assert stats["skipped_high_confidence"] == 1
    assert stats["skipped_low_confidence"] == 1
    assert stats["skipped_non_verified_predicate"] == 1
    assert stats["verified_accepted"] == 1
    assert stats["verified_rejected"] == 0
    assert len(accepted) == 4
    assert len(rejected) == 0


def test_stats_accumulate_across_calls():
    """Stats should accumulate across multiple verify_triples() calls."""
    llm = _make_llm("YES.")
    verifier = PredicateVerifier(llm=llm)

    triple = _make_triple(confidence=0.85)

    verifier.verify_triples([triple])
    verifier.verify_triples([triple])

    assert verifier.stats["total_input"] == 2
    assert verifier.stats["verified_accepted"] == 2


# ---------------------------------------------------------------------------
# 9. Parallel execution for multiple borderline triples
# ---------------------------------------------------------------------------


def test_parallel_execution():
    """All borderline triples should be verified in parallel."""
    llm = MagicMock()
    llm.generate.return_value = "YES — supported."
    verifier = PredicateVerifier(llm=llm)

    triples = [
        _make_triple(predicate=OntologyPredicate.GOVERNED_BY, confidence=0.85),
        _make_triple(
            predicate=OntologyPredicate.RELATED_TO,
            confidence=0.82,
            subject_class=OntologyClass.CONCEPT,
            object_class=OntologyClass.CONCEPT,
        ),
        _make_triple(
            predicate=OntologyPredicate.ASSESSED_BY,
            confidence=0.87,
            subject_class=OntologyClass.SKILL,
            object_class=OntologyClass.PROCEDURE,
        ),
        _make_triple(
            predicate=OntologyPredicate.PERFORMED_BY,
            confidence=0.84,
            subject_class=OntologyClass.PROCEDURE,
            object_class=OntologyClass.ROLE,
        ),
    ]

    accepted, rejected = verifier.verify_triples(triples)

    assert len(accepted) == 4
    assert len(rejected) == 0
    assert llm.generate.call_count == 4
    assert verifier.stats["verified_accepted"] == 4


# ---------------------------------------------------------------------------
# 10. reset_stats() clears counters
# ---------------------------------------------------------------------------


def test_reset_stats():
    llm = _make_llm("YES.")
    verifier = PredicateVerifier(llm=llm)

    triple = _make_triple(confidence=0.85)
    verifier.verify_triples([triple])

    assert verifier.stats["total_input"] == 1

    verifier.reset_stats()

    assert verifier.stats["total_input"] == 0
    assert verifier.stats["verified_accepted"] == 0
    assert verifier.stats["verified_rejected"] == 0
    assert verifier.stats["skipped_high_confidence"] == 0


# ---------------------------------------------------------------------------
# 11. verify_triples returns correct (accepted, rejected) split
# ---------------------------------------------------------------------------


def test_accepted_rejected_split():
    """Test that the returned tuple correctly separates accepted from rejected."""
    responses = ["YES — ok.", "NO — not supported.", "YES — ok."]
    call_count = {"n": 0}

    def mock_generate(prompt, **kwargs):
        r = responses[call_count["n"]]
        call_count["n"] += 1
        return r

    llm = MagicMock()
    llm.generate.side_effect = mock_generate
    verifier = PredicateVerifier(llm=llm)

    triples = [
        _make_triple(predicate=OntologyPredicate.GOVERNED_BY, confidence=0.85),
        _make_triple(
            predicate=OntologyPredicate.RELATED_TO,
            confidence=0.82,
            subject_class=OntologyClass.CONCEPT,
            object_class=OntologyClass.CONCEPT,
        ),
        _make_triple(
            predicate=OntologyPredicate.ASSESSED_BY,
            confidence=0.88,
            subject_class=OntologyClass.SKILL,
            object_class=OntologyClass.PROCEDURE,
        ),
    ]

    accepted, rejected = verifier.verify_triples(triples)

    assert len(accepted) == 2
    assert len(rejected) == 1
    assert verifier.stats["verified_accepted"] == 2
    assert verifier.stats["verified_rejected"] == 1


# ---------------------------------------------------------------------------
# 12. VERIFIED_PREDICATES coverage
# ---------------------------------------------------------------------------


def test_all_verified_predicates_trigger_llm():
    """Each predicate in VERIFIED_PREDICATES should trigger LLM verification in borderline range."""
    for predicate in VERIFIED_PREDICATES:
        llm = _make_llm("YES.")
        verifier = PredicateVerifier(llm=llm)

        triple = OntologyTriple(
            subject="Entity A",
            subject_class=OntologyClass.PROCEDURE,
            predicate=predicate,
            object="Entity B",
            object_class=OntologyClass.POLICY,
            confidence=0.85,
            evidence_span=_make_evidence(),
        )
        accepted, rejected = verifier.verify_triples([triple])

        assert len(accepted) == 1, f"Predicate {predicate} should be accepted via LLM YES"
        assert llm.generate.called, f"LLM should be called for predicate {predicate}"
