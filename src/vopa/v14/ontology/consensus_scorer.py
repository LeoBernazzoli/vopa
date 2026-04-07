"""
Consensus scorer for multi-pass relation extraction.

Scores consistency across multiple extraction passes (25% weight in final confidence).
"""

from dataclasses import dataclass
from typing import List, Set


@dataclass
class ConsensusScore:
    """Consensus score for a relation across multiple passes."""

    score: float  # 0.0 to 1.0
    total_passes: int
    passes_extracted: int
    agreement_ratio: float
    explanation: str


class ConsensusScorer:
    """
    Scores consensus for relations extracted across multiple LLM passes.

    Consensus score contributes 25% to final confidence score.

    Scoring:
    - 3/3 passes: 1.0
    - 2/3 passes: 0.67
    - 1/3 passes: 0.33
    - 0/3 passes: 0.0 (should not occur in practice)

    Generalized for N passes: score = passes_extracted / total_passes
    """

    def __init__(self, expected_passes: int = 3):
        """
        Initialize consensus scorer.

        Args:
            expected_passes: Expected number of extraction passes (default 3)
        """
        self.expected_passes = expected_passes

    def score_relation(
        self,
        relation_id: str,
        passes_with_relation: Set[int]
    ) -> ConsensusScore:
        """
        Score consensus for a single relation.

        Args:
            relation_id: Unique identifier for the relation
            passes_with_relation: Set of pass numbers (0-indexed) that extracted this relation

        Returns:
            ConsensusScore with score in [0.0, 1.0]
        """
        passes_extracted = len(passes_with_relation)
        agreement_ratio = passes_extracted / self.expected_passes

        score = agreement_ratio

        # Generate explanation
        pass_list = sorted(passes_with_relation)
        explanation = (
            f"{passes_extracted}/{self.expected_passes} passes "
            f"(passes: {pass_list})"
        )

        return ConsensusScore(
            score=score,
            total_passes=self.expected_passes,
            passes_extracted=passes_extracted,
            agreement_ratio=agreement_ratio,
            explanation=explanation
        )

    def score_batch(
        self,
        relations_by_pass: List[Set[str]]
    ) -> dict[str, ConsensusScore]:
        """
        Score consensus for all relations across multiple passes.

        Args:
            relations_by_pass: List of sets, where relations_by_pass[i] contains
                              relation IDs extracted in pass i

        Returns:
            Dict mapping relation_id -> ConsensusScore
        """
        if len(relations_by_pass) != self.expected_passes:
            raise ValueError(
                f"Expected {self.expected_passes} passes, got {len(relations_by_pass)}"
            )

        # Collect all unique relations
        all_relations: Set[str] = set()
        for pass_relations in relations_by_pass:
            all_relations.update(pass_relations)

        # Score each relation
        results = {}
        for relation_id in all_relations:
            # Find which passes extracted this relation
            passes_with_relation = {
                pass_idx
                for pass_idx, pass_relations in enumerate(relations_by_pass)
                if relation_id in pass_relations
            }

            results[relation_id] = self.score_relation(
                relation_id,
                passes_with_relation
            )

        return results
