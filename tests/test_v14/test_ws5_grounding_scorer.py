"""
Tests for grounding scorer (40% weight in confidence).
"""

import pytest

from vopa.v14.ontology.grounding_scorer import (
    EvidenceSpan,
    GroundingScore,
    GroundingScorer,
)


class TestGroundingScorer:
    """Test evidence grounding quality scoring."""

    def test_no_evidence_zero_score(self):
        """No evidence should result in zero score."""
        scorer = GroundingScorer()
        result = scorer.score_relation(None)

        assert result.score == 0.0
        assert not result.evidence_present
        assert result.evidence_length == 0
        assert "No evidence" in result.explanation

    def test_empty_evidence_zero_score(self):
        """Empty evidence text should result in zero score."""
        scorer = GroundingScorer()
        span = EvidenceSpan(text="   ", start_char=0, end_char=3)
        result = scorer.score_relation(span)

        assert result.score == 0.0
        assert not result.evidence_present

    def test_very_short_evidence_low_score(self):
        """Very short evidence should have low score."""
        scorer = GroundingScorer()
        span = EvidenceSpan(text="short", start_char=0, end_char=5)
        result = scorer.score_relation(span)

        assert result.evidence_present
        assert result.evidence_length == 5
        # Should be less than 0.5 (below MIN_EVIDENCE_CHARS threshold)
        assert 0.0 < result.score < 0.5

    def test_minimal_evidence_partial_score(self):
        """Minimal acceptable evidence (20 chars) should score ~0.5."""
        scorer = GroundingScorer()
        text = "a" * 20  # Exactly MIN_EVIDENCE_CHARS
        span = EvidenceSpan(text=text, start_char=0, end_char=20)
        result = scorer.score_relation(span)

        assert result.evidence_present
        assert result.evidence_length == 20
        assert 0.45 <= result.score <= 0.55

    def test_optimal_evidence_high_score(self):
        """Optimal evidence (100 chars) should score 1.0."""
        scorer = GroundingScorer()
        text = "a" * 100  # Exactly OPTIMAL_EVIDENCE_CHARS
        span = EvidenceSpan(text=text, start_char=0, end_char=100)
        result = scorer.score_relation(span)

        assert result.evidence_present
        assert result.evidence_length == 100
        assert result.score == pytest.approx(1.0, abs=0.01)

    def test_medium_evidence_scores_between_half_and_one(self):
        """Evidence between MIN and OPTIMAL should score 0.5-1.0."""
        scorer = GroundingScorer()
        text = "a" * 60  # Between 20 and 100
        span = EvidenceSpan(text=text, start_char=0, end_char=60)
        result = scorer.score_relation(span)

        assert result.evidence_present
        assert 0.5 < result.score < 1.0

    def test_excessive_evidence_slight_penalty(self):
        """Very long evidence should have slight diminishing returns."""
        scorer = GroundingScorer()
        text = "a" * 300  # MAX_EVIDENCE_CHARS
        span = EvidenceSpan(text=text, start_char=0, end_char=300)
        result = scorer.score_relation(span)

        assert result.evidence_present
        # Should be high but slightly less than optimal
        assert 0.85 <= result.score <= 1.0

    def test_no_overlap_no_penalty(self):
        """Non-overlapping evidence spans should have no penalty."""
        scorer = GroundingScorer()
        target = EvidenceSpan(text="a" * 100, start_char=0, end_char=100, chunk_id="c1")
        others = [
            EvidenceSpan(text="b" * 100, start_char=200, end_char=300, chunk_id="c1")
        ]
        result = scorer.score_relation(target, others)

        assert result.span_overlap_penalty == 0.0
        assert result.score == pytest.approx(1.0, abs=0.01)

    def test_partial_overlap_penalty(self):
        """Overlapping evidence spans should trigger penalty."""
        scorer = GroundingScorer()
        target = EvidenceSpan(text="a" * 100, start_char=0, end_char=100, chunk_id="c1")
        # 50% overlap (50 chars out of 100)
        others = [
            EvidenceSpan(text="b" * 100, start_char=50, end_char=150, chunk_id="c1")
        ]
        result = scorer.score_relation(target, others)

        # Should have overlap penalty since 50% > 30% threshold
        assert result.span_overlap_penalty > 0.0
        # Score should be reduced
        assert result.score < 1.0

    def test_complete_overlap_high_penalty(self):
        """Complete overlap should have significant penalty."""
        scorer = GroundingScorer()
        target = EvidenceSpan(text="a" * 100, start_char=0, end_char=100, chunk_id="c1")
        # 100% overlap
        others = [
            EvidenceSpan(text="a" * 100, start_char=0, end_char=100, chunk_id="c1")
        ]
        result = scorer.score_relation(target, others)

        # Should have high overlap penalty
        assert result.span_overlap_penalty > 0.3
        # Score should be significantly reduced
        assert result.score < 0.8

    def test_different_chunks_no_overlap_check(self):
        """Spans from different chunks should not trigger overlap penalty."""
        scorer = GroundingScorer()
        target = EvidenceSpan(text="a" * 100, start_char=0, end_char=100, chunk_id="c1")
        # Same char positions but different chunk
        others = [
            EvidenceSpan(text="b" * 100, start_char=0, end_char=100, chunk_id="c2")
        ]
        result = scorer.score_relation(target, others)

        # No penalty since different chunks
        assert result.span_overlap_penalty == 0.0

    def test_slight_overlap_below_threshold_no_penalty(self):
        """Overlap below 30% threshold should not trigger penalty."""
        scorer = GroundingScorer()
        target = EvidenceSpan(text="a" * 100, start_char=0, end_char=100, chunk_id="c1")
        # 20% overlap (20 chars)
        others = [
            EvidenceSpan(text="b" * 100, start_char=80, end_char=180, chunk_id="c1")
        ]
        result = scorer.score_relation(target, others)

        # Should have no penalty (below threshold)
        assert result.span_overlap_penalty == 0.0

    def test_explanation_includes_metrics(self):
        """Explanation should include key metrics."""
        scorer = GroundingScorer()
        span = EvidenceSpan(text="a" * 100, start_char=0, end_char=100)
        result = scorer.score_relation(span)

        explanation = result.explanation
        assert "Evidence length" in explanation or "length" in explanation.lower()
        assert "100" in explanation
