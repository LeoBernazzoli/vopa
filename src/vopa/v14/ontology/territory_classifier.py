"""Territory classifier for known vs unknown chunk routing.

This module implements the WS5 Phase 1 territory classification:
- Known territory: chunks with recognized entities/relations from CKB
- Unknown territory: chunks with no recognized entities/relations

Phase 1 Policy:
- Known chunks → ontology mapping → SHACL validation → serving
- Unknown chunks → log-only, NO serving
"""

import logging
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class TerritoryType(str, Enum):
    """Territory classification for chunks."""

    KNOWN = "known"
    UNKNOWN = "unknown"


@dataclass
class TerritoryClassification:
    """Result of territory classification."""

    chunk_id: str
    territory: TerritoryType
    confidence: float  # 0.0-1.0
    recognized_entity_count: int
    recognized_relation_count: int
    total_tokens: int
    reason: str


class TerritoryClassifier:
    """Classifies chunks as known or unknown territory.

    Known territory: chunks that contain recognized entities or relations from the CKB.
    Unknown territory: chunks with no recognized content.

    Phase 1 behavior:
    - Known chunks proceed to ontology mapping
    - Unknown chunks are logged but excluded from serving
    """

    def __init__(
        self,
        min_entity_threshold: int = 1,
        min_relation_threshold: int = 1,  # Changed from 0 to 1
        min_confidence_for_known: float = 0.3,
    ) -> None:
        """Initialize territory classifier.

        Args:
            min_entity_threshold: Minimum recognized entities for known territory (default 1).
            min_relation_threshold: Minimum recognized relations for known territory (default 1).
            min_confidence_for_known: Minimum confidence to consider territory known (default 0.3).
        """
        self.min_entity_threshold = min_entity_threshold
        self.min_relation_threshold = min_relation_threshold
        self.min_confidence_for_known = min_confidence_for_known

    def classify(
        self,
        chunk_id: str,
        chunk_text: str,
        recognized_entities: list[str],
        recognized_relations: list[str],
    ) -> TerritoryClassification:
        """Classify a chunk as known or unknown territory.

        Args:
            chunk_id: Unique chunk identifier.
            chunk_text: Text content of the chunk.
            recognized_entities: List of recognized entity IDs from CKB.
            recognized_relations: List of recognized relation IDs from CKB.

        Returns:
            TerritoryClassification result.
        """
        entity_count = len(recognized_entities)
        relation_count = len(recognized_relations)
        token_count = len(chunk_text.split())

        # Determine territory based on thresholds
        is_known = (
            entity_count >= self.min_entity_threshold
            or relation_count >= self.min_relation_threshold
        )

        if is_known:
            territory = TerritoryType.KNOWN
            # Confidence based on density of recognized content
            total_recognized = entity_count + relation_count
            density = total_recognized / max(token_count, 1)
            # Scale confidence: 0.3 base + up to 0.7 from density (capped at 1.0)
            confidence = min(self.min_confidence_for_known + density * 5.0, 1.0)
            reason = f"Contains {entity_count} recognized entities and {relation_count} relations"
        else:
            territory = TerritoryType.UNKNOWN
            confidence = 0.0
            reason = f"No recognized entities or relations (entities={entity_count}, relations={relation_count})"

        logger.debug(
            f"Chunk {chunk_id} classified as {territory.value} (confidence={confidence:.2f}): {reason}"
        )

        return TerritoryClassification(
            chunk_id=chunk_id,
            territory=territory,
            confidence=confidence,
            recognized_entity_count=entity_count,
            recognized_relation_count=relation_count,
            total_tokens=token_count,
            reason=reason,
        )

    def should_process_for_serving(self, classification: TerritoryClassification) -> bool:
        """Check if a chunk should be processed for serving based on Phase 1 policy.

        Phase 1: Only known territory is processed for serving.

        Args:
            classification: Territory classification result.

        Returns:
            True if chunk should be processed for serving, False otherwise.
        """
        return classification.territory == TerritoryType.KNOWN


def classify_chunk(
    chunk_id: str,
    chunk_text: str,
    recognized_entities: list[str],
    recognized_relations: list[str],
) -> TerritoryClassification:
    """Convenience function to classify a single chunk.

    Args:
        chunk_id: Unique chunk identifier.
        chunk_text: Text content.
        recognized_entities: List of recognized entity IDs.
        recognized_relations: List of recognized relation IDs.

    Returns:
        TerritoryClassification result.
    """
    classifier = TerritoryClassifier()
    return classifier.classify(chunk_id, chunk_text, recognized_entities, recognized_relations)
