"""
Grounding scorer for ontology relations.

Scores evidence quality for extracted relations (40% weight in final confidence).
"""

from dataclasses import dataclass
from typing import Optional


@dataclass
class EvidenceSpan:
    """Text span supporting a relation."""

    text: str
    start_char: int
    end_char: int
    chunk_id: Optional[str] = None


@dataclass
class GroundingScore:
    """Grounding quality score for a relation."""

    score: float  # 0.0 to 1.0
    evidence_present: bool
    evidence_length: int
    span_overlap_penalty: float  # 0.0 (no penalty) to 1.0 (full penalty)
    explanation: str


class GroundingScorer:
    """
    Scores the quality of evidence grounding for extracted relations.

    Grounding score contributes 40% to final confidence score.

    Scoring factors:
    - Evidence presence (binary)
    - Evidence length (longer = better, up to threshold)
    - Span overlap penalty (overlapping spans = lower confidence)
    """

    # Min/max evidence length thresholds for scoring
    MIN_EVIDENCE_CHARS = 20
    OPTIMAL_EVIDENCE_CHARS = 100
    MAX_EVIDENCE_CHARS = 300

    # Overlap penalty threshold
    MAX_OVERLAP_RATIO = 0.3  # >30% overlap triggers penalty

    def __init__(self):
        pass

    def score_relation(
        self,
        evidence_span: Optional[EvidenceSpan],
        other_evidence_spans: Optional[list[EvidenceSpan]] = None
    ) -> GroundingScore:
        """
        Score grounding quality for a single relation.

        Args:
            evidence_span: The evidence span for this relation
            other_evidence_spans: Evidence spans from other relations (for overlap detection)

        Returns:
            GroundingScore with score in [0.0, 1.0]
        """
        # No evidence = zero score
        if evidence_span is None or not evidence_span.text.strip():
            return GroundingScore(
                score=0.0,
                evidence_present=False,
                evidence_length=0,
                span_overlap_penalty=0.0,
                explanation="No evidence provided"
            )

        evidence_length = len(evidence_span.text)

        # Evidence length score (0.0 to 1.0)
        if evidence_length < self.MIN_EVIDENCE_CHARS:
            length_score = evidence_length / self.MIN_EVIDENCE_CHARS * 0.5  # Up to 0.5
        elif evidence_length <= self.OPTIMAL_EVIDENCE_CHARS:
            # Linear interpolation from 0.5 to 1.0
            range_size = self.OPTIMAL_EVIDENCE_CHARS - self.MIN_EVIDENCE_CHARS
            offset = evidence_length - self.MIN_EVIDENCE_CHARS
            length_score = 0.5 + (offset / range_size) * 0.5
        else:
            # Diminishing returns for very long evidence
            excess = evidence_length - self.OPTIMAL_EVIDENCE_CHARS
            max_excess = self.MAX_EVIDENCE_CHARS - self.OPTIMAL_EVIDENCE_CHARS
            penalty = min(excess / max_excess, 1.0) * 0.1
            length_score = 1.0 - penalty

        # Calculate overlap penalty
        overlap_penalty = 0.0
        if other_evidence_spans:
            overlap_penalty = self._calculate_overlap_penalty(
                evidence_span,
                other_evidence_spans
            )

        # Final score: length_score reduced by overlap penalty
        final_score = length_score * (1.0 - overlap_penalty)

        explanation_parts = [
            f"Evidence length: {evidence_length} chars",
            f"Length score: {length_score:.2f}"
        ]
        if overlap_penalty > 0:
            explanation_parts.append(f"Overlap penalty: {overlap_penalty:.2f}")

        return GroundingScore(
            score=max(0.0, min(1.0, final_score)),
            evidence_present=True,
            evidence_length=evidence_length,
            span_overlap_penalty=overlap_penalty,
            explanation="; ".join(explanation_parts)
        )

    def _calculate_overlap_penalty(
        self,
        target_span: EvidenceSpan,
        other_spans: list[EvidenceSpan]
    ) -> float:
        """
        Calculate penalty for overlapping evidence spans.

        High overlap suggests relations may be confounded or evidence is being reused.

        Args:
            target_span: The span to check
            other_spans: Other spans to check against

        Returns:
            Penalty factor in [0.0, 1.0]
        """
        if not other_spans:
            return 0.0

        max_overlap_ratio = 0.0

        for other_span in other_spans:
            # Only compare spans from the same chunk
            if (target_span.chunk_id and other_span.chunk_id and
                    target_span.chunk_id != other_span.chunk_id):
                continue

            # Calculate character overlap
            overlap_start = max(target_span.start_char, other_span.start_char)
            overlap_end = min(target_span.end_char, other_span.end_char)

            if overlap_end > overlap_start:
                overlap_chars = overlap_end - overlap_start
                target_length = target_span.end_char - target_span.start_char
                overlap_ratio = overlap_chars / target_length if target_length > 0 else 0.0
                max_overlap_ratio = max(max_overlap_ratio, overlap_ratio)

        # Apply penalty if overlap exceeds threshold
        if max_overlap_ratio > self.MAX_OVERLAP_RATIO:
            # Linear penalty from threshold to 100% overlap
            excess = max_overlap_ratio - self.MAX_OVERLAP_RATIO
            max_excess = 1.0 - self.MAX_OVERLAP_RATIO
            penalty = (excess / max_excess) * 0.5  # Max 50% penalty
            return penalty

        return 0.0
