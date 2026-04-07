"""
Tests for consensus scorer (25% weight in confidence).
"""

import pytest

from vopa.v14.ontology.consensus_scorer import ConsensusScore, ConsensusScorer


class TestConsensusScorer:
    """Test multi-pass consensus scoring."""

    def test_three_of_three_passes_perfect_score(self):
        """Relation extracted in all 3 passes should score 1.0."""
        scorer = ConsensusScorer(expected_passes=3)
        result = scorer.score_relation("rel1", passes_with_relation={0, 1, 2})

        assert result.score == 1.0
        assert result.total_passes == 3
        assert result.passes_extracted == 3
        assert result.agreement_ratio == 1.0
        assert "3/3" in result.explanation

    def test_two_of_three_passes_partial_score(self):
        """Relation in 2 of 3 passes should score 0.67."""
        scorer = ConsensusScorer(expected_passes=3)
        result = scorer.score_relation("rel1", passes_with_relation={0, 2})

        assert result.score == pytest.approx(0.67, abs=0.01)
        assert result.passes_extracted == 2
        assert result.agreement_ratio == pytest.approx(0.67, abs=0.01)
        assert "2/3" in result.explanation

    def test_one_of_three_passes_low_score(self):
        """Relation in only 1 of 3 passes should score 0.33."""
        scorer = ConsensusScorer(expected_passes=3)
        result = scorer.score_relation("rel1", passes_with_relation={1})

        assert result.score == pytest.approx(0.33, abs=0.01)
        assert result.passes_extracted == 1
        assert result.agreement_ratio == pytest.approx(0.33, abs=0.01)
        assert "1/3" in result.explanation

    def test_zero_passes_zero_score(self):
        """Relation in 0 passes should score 0.0 (edge case)."""
        scorer = ConsensusScorer(expected_passes=3)
        result = scorer.score_relation("rel1", passes_with_relation=set())

        assert result.score == 0.0
        assert result.passes_extracted == 0
        assert result.agreement_ratio == 0.0

    def test_custom_pass_count(self):
        """Scorer should work with custom number of passes."""
        scorer = ConsensusScorer(expected_passes=5)
        result = scorer.score_relation("rel1", passes_with_relation={0, 2, 4})

        assert result.score == pytest.approx(0.6, abs=0.01)  # 3/5
        assert result.total_passes == 5
        assert result.passes_extracted == 3

    def test_batch_scoring_all_relations(self):
        """Batch scoring should score all unique relations."""
        scorer = ConsensusScorer(expected_passes=3)
        relations_by_pass = [
            {"rel1", "rel2", "rel3"},  # Pass 0
            {"rel1", "rel2"},          # Pass 1
            {"rel1", "rel3"},          # Pass 2
        ]
        results = scorer.score_batch(relations_by_pass)

        assert len(results) == 3
        assert "rel1" in results
        assert "rel2" in results
        assert "rel3" in results

    def test_batch_scoring_perfect_consensus(self):
        """Batch scoring: relation in all passes should score 1.0."""
        scorer = ConsensusScorer(expected_passes=3)
        relations_by_pass = [
            {"rel1"},
            {"rel1"},
            {"rel1"},
        ]
        results = scorer.score_batch(relations_by_pass)

        assert results["rel1"].score == 1.0
        assert results["rel1"].passes_extracted == 3

    def test_batch_scoring_mixed_consensus(self):
        """Batch scoring: relations with different consensus levels."""
        scorer = ConsensusScorer(expected_passes=3)
        relations_by_pass = [
            {"rel1", "rel2", "rel3"},  # Pass 0
            {"rel1", "rel2"},          # Pass 1
            {"rel1"},                  # Pass 2
        ]
        results = scorer.score_batch(relations_by_pass)

        # rel1: 3/3 = 1.0
        assert results["rel1"].score == pytest.approx(1.0)
        # rel2: 2/3 = 0.67
        assert results["rel2"].score == pytest.approx(0.67, abs=0.01)
        # rel3: 1/3 = 0.33
        assert results["rel3"].score == pytest.approx(0.33, abs=0.01)

    def test_batch_scoring_wrong_pass_count_raises(self):
        """Batch scoring should raise if pass count doesn't match."""
        scorer = ConsensusScorer(expected_passes=3)
        relations_by_pass = [
            {"rel1"},
            {"rel1"},
        ]  # Only 2 passes

        with pytest.raises(ValueError, match="Expected 3 passes"):
            scorer.score_batch(relations_by_pass)

    def test_batch_scoring_empty_passes(self):
        """Batch scoring should handle empty pass sets."""
        scorer = ConsensusScorer(expected_passes=3)
        relations_by_pass = [
            {"rel1"},
            set(),     # Empty pass
            {"rel1"},
        ]
        results = scorer.score_batch(relations_by_pass)

        assert results["rel1"].score == pytest.approx(0.67, abs=0.01)  # 2/3

    def test_explanation_contains_pass_indices(self):
        """Explanation should show which passes extracted the relation."""
        scorer = ConsensusScorer(expected_passes=3)
        result = scorer.score_relation("rel1", passes_with_relation={0, 2})

        explanation = result.explanation
        # Should mention passes 0 and 2
        assert "0" in explanation
        assert "2" in explanation
        assert "2/3" in explanation
