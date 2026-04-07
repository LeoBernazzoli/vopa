"""K-Voting Entity Extractor - Consensus-based extraction.

Runs K extraction rounds and keeps entities with consensus,
reducing hallucinations and improving extraction reliability.
"""

import logging
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Protocol

logger = logging.getLogger(__name__)


class EntityExtractorProtocol(Protocol):
    """Protocol for entity extraction."""

    def extract_entities(
        self, text: str, section: str, document_id: str
    ) -> list[dict[str, Any]]:
        ...


class KVotingEntityExtractor:
    """Runs K extraction rounds and keeps entities with consensus.

    For each candidate entity:
    1. Count how many of the K runs it appears in (fuzzy match on canonical_name)
    2. If it appears in >= consensus_threshold * K runs -> keep
    3. Confidence: average of confidences from runs where it appears
    4. Definition: take the longest
    5. Aliases: union of all aliases
    """

    def __init__(
        self,
        base_extractor: EntityExtractorProtocol,
        k: int = 3,
        consensus_threshold: float = 0.66,
    ) -> None:
        self.base_extractor = base_extractor
        self.k = max(1, k)
        self.consensus_threshold = consensus_threshold

    def extract_entities(
        self, text: str, section: str, document_id: str
    ) -> list[dict[str, Any]]:
        """Run K extractions and return consensus entities."""
        if not text.strip():
            return []

        # Run K extraction rounds in parallel (no rate limits)
        all_runs: list[list[dict[str, Any]]] = []

        def _run_round(i: int) -> list[dict[str, Any]]:
            return self.base_extractor.extract_entities(text, section, document_id)

        with ThreadPoolExecutor(max_workers=self.k) as pool:
            futures = {pool.submit(_run_round, i): i for i in range(self.k)}
            for future in as_completed(futures):
                try:
                    all_runs.append(future.result())
                except Exception:
                    logger.warning(f"K-Voting: extraction round {futures[future]+1} failed")

        if not all_runs:
            return []

        # Collect all unique entity candidates across runs
        candidates = self._collect_candidates(all_runs)

        # Filter by consensus threshold
        min_appearances = max(1, math.ceil(self.consensus_threshold * len(all_runs)))
        consensus_entities = [
            c for c in candidates if c["appearances"] >= min_appearances
        ]

        # Convert back to standard entity dict format
        return [self._to_entity_dict(c) for c in consensus_entities]

    def _collect_candidates(
        self, all_runs: list[list[dict[str, Any]]]
    ) -> list[dict[str, Any]]:
        """Collect and merge entity candidates across all runs.

        Groups entities by normalized canonical_name using fuzzy matching.
        """
        merged: dict[str, dict[str, Any]] = {}

        for run in all_runs:
            for entity in run:
                name = entity.get("canonical_name", "").strip()
                if not name:
                    continue

                key = self._normalize_name(name)

                # Try to find an existing match
                match_key = self._find_match(key, merged)

                if match_key:
                    # Merge into existing candidate
                    existing = merged[match_key]
                    existing["appearances"] += 1
                    existing["confidences"].append(
                        entity.get("confidence", 0.5)
                    )
                    # Keep longest definition
                    new_def = entity.get("definition", "")
                    if len(new_def) > len(existing.get("definition", "")):
                        existing["definition"] = new_def
                    # Union aliases
                    new_aliases = entity.get("aliases", [])
                    if isinstance(new_aliases, list):
                        for alias in new_aliases:
                            if alias not in existing["aliases"]:
                                existing["aliases"].append(alias)
                    # Keep entity_type from first occurrence
                else:
                    # New candidate
                    merged[key] = {
                        "canonical_name": name,
                        "entity_type": entity.get("entity_type", "concept"),
                        "definition": entity.get("definition", ""),
                        "aliases": list(entity.get("aliases", [])) if isinstance(entity.get("aliases"), list) else [],
                        "confidence": entity.get("confidence", 0.5),
                        "confidences": [entity.get("confidence", 0.5)],
                        "appearances": 1,
                    }

        return list(merged.values())

    def _find_match(
        self, key: str, merged: dict[str, dict[str, Any]]
    ) -> str | None:
        """Find a matching key in merged candidates using fuzzy matching."""
        # Exact match
        if key in merged:
            return key

        # Check if key is contained in or contains any existing key
        for existing_key in merged:
            if self._is_fuzzy_match(key, existing_key):
                return existing_key

        return None

    @staticmethod
    def _normalize_name(name: str) -> str:
        """Normalize entity name for comparison."""
        return name.lower().strip()

    @staticmethod
    def _is_fuzzy_match(a: str, b: str) -> bool:
        """Check if two normalized names are fuzzy matches.

        Matches if:
        - One contains the other and the contained is >60% of the longer
        - Names share >80% of their words
        """
        if a == b:
            return True

        # Containment check
        shorter, longer = (a, b) if len(a) <= len(b) else (b, a)
        if shorter in longer and len(shorter) > 3:
            if len(shorter) / len(longer) > 0.6:
                return True

        # Word overlap check
        words_a = set(a.split())
        words_b = set(b.split())
        if not words_a or not words_b:
            return False

        intersection = words_a & words_b
        smaller_set = min(len(words_a), len(words_b))
        if smaller_set > 0 and len(intersection) / smaller_set >= 0.8:
            return True

        return False

    @staticmethod
    def _to_entity_dict(candidate: dict[str, Any]) -> dict[str, Any]:
        """Convert merged candidate back to standard entity dict."""
        confidences = candidate.get("confidences", [])
        avg_confidence = sum(confidences) / len(confidences) if confidences else 0.5

        return {
            "canonical_name": candidate["canonical_name"],
            "entity_type": candidate["entity_type"],
            "definition": candidate.get("definition", ""),
            "aliases": candidate.get("aliases", []),
            "confidence": round(avg_confidence, 3),
        }
