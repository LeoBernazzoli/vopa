"""
Tests for confidence calculator (grounding 40% + coherence 35% + consensus 25%).
"""

import pytest

from vopa.v14.ontology.confidence_calculator import (
    ConfidenceCalculator,
    ConfidenceScore,
)


class TestConfidenceCalculator:
    """Test final confidence score calculation."""

    def test_weights_sum_to_one(self):
        """Calculator weights should sum to exactly 1.0."""
        calc = ConfidenceCalculator()
        total = (
            calc.GROUNDING_WEIGHT +
            calc.COHERENCE_WEIGHT +
            calc.CONSENSUS_WEIGHT
        )
        assert total == pytest.approx(1.0, abs=1e-6)

    def test_exact_weight_values(self):
        """Weights should match specification exactly."""
        calc = ConfidenceCalculator()
        assert calc.GROUNDING_WEIGHT == 0.40
        assert calc.COHERENCE_WEIGHT == 0.35
        assert calc.CONSENSUS_WEIGHT == 0.25

    def test_all_perfect_scores(self):
        """All 1.0 scores should give confidence 1.0."""
        calc = ConfidenceCalculator()
        result = calc.calculate(
            grounding_score=1.0,
            coherence_score=1.0,
            consensus_score=1.0
        )

        assert result.confidence == pytest.approx(1.0, abs=1e-6)
        assert result.grounding_score == 1.0
        assert result.coherence_score == 1.0
        assert result.consensus_score == 1.0

    def test_all_zero_scores(self):
        """All 0.0 scores should give confidence 0.0."""
        calc = ConfidenceCalculator()
        result = calc.calculate(
            grounding_score=0.0,
            coherence_score=0.0,
            consensus_score=0.0
        )

        assert result.confidence == pytest.approx(0.0, abs=1e-6)

    def test_grounding_weight_40_percent(self):
        """Grounding should contribute 40% to final score."""
        calc = ConfidenceCalculator()
        # Only grounding = 1.0, others = 0.0
        result = calc.calculate(
            grounding_score=1.0,
            coherence_score=0.0,
            consensus_score=0.0
        )

        assert result.confidence == pytest.approx(0.40, abs=1e-6)

    def test_coherence_weight_35_percent(self):
        """Coherence should contribute 35% to final score."""
        calc = ConfidenceCalculator()
        # Only coherence = 1.0, others = 0.0
        result = calc.calculate(
            grounding_score=0.0,
            coherence_score=1.0,
            consensus_score=0.0
        )

        assert result.confidence == pytest.approx(0.35, abs=1e-6)

    def test_consensus_weight_25_percent(self):
        """Consensus should contribute 25% to final score."""
        calc = ConfidenceCalculator()
        # Only consensus = 1.0, others = 0.0
        result = calc.calculate(
            grounding_score=0.0,
            coherence_score=0.0,
            consensus_score=1.0
        )

        assert result.confidence == pytest.approx(0.25, abs=1e-6)

    def test_mixed_scores_correct_weighting(self):
        """Mixed scores should be weighted correctly."""
        calc = ConfidenceCalculator()
        result = calc.calculate(
            grounding_score=0.8,
            coherence_score=0.6,
            consensus_score=0.4
        )

        # Expected: 0.8*0.40 + 0.6*0.35 + 0.4*0.25
        expected = 0.8 * 0.40 + 0.6 * 0.35 + 0.4 * 0.25
        assert result.confidence == pytest.approx(expected, abs=1e-6)

    def test_typical_high_confidence_case(self):
        """Typical high-confidence relation."""
        calc = ConfidenceCalculator()
        result = calc.calculate(
            grounding_score=0.95,
            coherence_score=0.90,
            consensus_score=1.0
        )

        # Should be high (>0.9)
        assert result.confidence > 0.9
        assert result.confidence <= 1.0

    def test_typical_low_confidence_case(self):
        """Typical low-confidence relation."""
        calc = ConfidenceCalculator()
        result = calc.calculate(
            grounding_score=0.3,
            coherence_score=0.4,
            consensus_score=0.33
        )

        # Should be low (<0.4)
        assert result.confidence < 0.4
        assert result.confidence >= 0.0

    def test_invalid_grounding_score_raises(self):
        """Grounding score outside [0,1] should raise ValueError."""
        calc = ConfidenceCalculator()

        with pytest.raises(ValueError, match="grounding_score"):
            calc.calculate(
                grounding_score=1.5,
                coherence_score=0.5,
                consensus_score=0.5
            )

        with pytest.raises(ValueError, match="grounding_score"):
            calc.calculate(
                grounding_score=-0.1,
                coherence_score=0.5,
                consensus_score=0.5
            )

    def test_invalid_coherence_score_raises(self):
        """Coherence score outside [0,1] should raise ValueError."""
        calc = ConfidenceCalculator()

        with pytest.raises(ValueError, match="coherence_score"):
            calc.calculate(
                grounding_score=0.5,
                coherence_score=1.1,
                consensus_score=0.5
            )

    def test_invalid_consensus_score_raises(self):
        """Consensus score outside [0,1] should raise ValueError."""
        calc = ConfidenceCalculator()

        with pytest.raises(ValueError, match="consensus_score"):
            calc.calculate(
                grounding_score=0.5,
                coherence_score=0.5,
                consensus_score=-0.5
            )

    def test_breakdown_string_format(self):
        """Breakdown should show the formula."""
        calc = ConfidenceCalculator()
        result = calc.calculate(
            grounding_score=0.8,
            coherence_score=0.6,
            consensus_score=0.4
        )

        breakdown = result.breakdown
        assert "grounding" in breakdown
        assert "coherence" in breakdown
        assert "consensus" in breakdown
        assert "0.40" in breakdown or "0.4" in breakdown
        assert "0.35" in breakdown
        assert "0.25" in breakdown

    def test_string_representation(self):
        """String representation should be informative."""
        calc = ConfidenceCalculator()
        result = calc.calculate(
            grounding_score=0.8,
            coherence_score=0.6,
            consensus_score=0.4
        )

        result_str = str(result)
        assert "Confidence" in result_str
        assert "grounding" in result_str
        assert "coherence" in result_str
        assert "consensus" in result_str

    def test_batch_calculation(self):
        """Batch calculation should process multiple relations."""
        calc = ConfidenceCalculator()
        scores = [
            (1.0, 1.0, 1.0),
            (0.8, 0.6, 0.4),
            (0.0, 0.0, 0.0),
        ]
        results = calc.calculate_batch(scores)

        assert len(results) == 3
        assert results[0].confidence == pytest.approx(1.0, abs=1e-6)
        assert results[2].confidence == pytest.approx(0.0, abs=1e-6)

    def test_boundary_scores_valid(self):
        """Boundary scores (0.0 and 1.0) should be valid."""
        calc = ConfidenceCalculator()

        # All zeros
        result1 = calc.calculate(0.0, 0.0, 0.0)
        assert result1.confidence == 0.0

        # All ones
        result2 = calc.calculate(1.0, 1.0, 1.0)
        assert result2.confidence == 1.0

        # Mixed boundaries
        result3 = calc.calculate(1.0, 0.0, 1.0)
        assert 0.0 <= result3.confidence <= 1.0
