"""
Confidence calculator for ontology relations.

Combines grounding, coherence, and consensus scores into final confidence score.

Formula: confidence = grounding * 0.40 + coherence * 0.35 + consensus * 0.25
"""

from dataclasses import dataclass


@dataclass
class ConfidenceScore:
    """Final confidence score for a relation."""

    confidence: float  # 0.0 to 1.0
    grounding_score: float
    coherence_score: float
    consensus_score: float
    breakdown: str

    def __str__(self) -> str:
        return (
            f"Confidence: {self.confidence:.3f} "
            f"(grounding={self.grounding_score:.3f} * 0.40 + "
            f"coherence={self.coherence_score:.3f} * 0.35 + "
            f"consensus={self.consensus_score:.3f} * 0.25)"
        )


class ConfidenceCalculator:
    """
    Calculates final confidence score from component scores.

    Formula:
    - Grounding: 40% weight (evidence quality)
    - Coherence: 35% weight (graph structure consistency)
    - Consensus: 25% weight (multi-pass agreement)

    All component scores must be in [0.0, 1.0].
    """

    # Official weights from WS5 spec
    GROUNDING_WEIGHT = 0.40
    COHERENCE_WEIGHT = 0.35
    CONSENSUS_WEIGHT = 0.25

    def __init__(self):
        # Verify weights sum to 1.0
        total = self.GROUNDING_WEIGHT + self.COHERENCE_WEIGHT + self.CONSENSUS_WEIGHT
        assert abs(total - 1.0) < 1e-6, f"Weights must sum to 1.0, got {total}"

    def calculate(
        self,
        grounding_score: float,
        coherence_score: float,
        consensus_score: float
    ) -> ConfidenceScore:
        """
        Calculate final confidence score.

        Args:
            grounding_score: Evidence quality score [0.0, 1.0]
            coherence_score: Graph coherence score [0.0, 1.0]
            consensus_score: Multi-pass consensus score [0.0, 1.0]

        Returns:
            ConfidenceScore with weighted combination

        Raises:
            ValueError: If any score is outside [0.0, 1.0]
        """
        # Validate inputs
        for score, name in [
            (grounding_score, "grounding"),
            (coherence_score, "coherence"),
            (consensus_score, "consensus")
        ]:
            if not (0.0 <= score <= 1.0):
                raise ValueError(
                    f"{name}_score must be in [0.0, 1.0], got {score}"
                )

        # Calculate weighted sum
        confidence = (
            grounding_score * self.GROUNDING_WEIGHT +
            coherence_score * self.COHERENCE_WEIGHT +
            consensus_score * self.CONSENSUS_WEIGHT
        )

        # Generate breakdown string
        breakdown = (
            f"grounding={grounding_score:.3f}*{self.GROUNDING_WEIGHT} + "
            f"coherence={coherence_score:.3f}*{self.COHERENCE_WEIGHT} + "
            f"consensus={consensus_score:.3f}*{self.CONSENSUS_WEIGHT}"
        )

        return ConfidenceScore(
            confidence=confidence,
            grounding_score=grounding_score,
            coherence_score=coherence_score,
            consensus_score=consensus_score,
            breakdown=breakdown
        )

    def calculate_batch(
        self,
        scores: list[tuple[float, float, float]]
    ) -> list[ConfidenceScore]:
        """
        Calculate confidence for multiple relations.

        Args:
            scores: List of (grounding, coherence, consensus) tuples

        Returns:
            List of ConfidenceScore objects
        """
        return [
            self.calculate(grounding, coherence, consensus)
            for grounding, coherence, consensus in scores
        ]
