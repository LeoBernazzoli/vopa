"""LLM-based relation extraction using Claude.

Implements RelationExtractorProtocol with structured JSON output.
Falls back to SimpleRelationExtractor on error.
"""

import json
import logging
import re
from typing import Any

from vopa.v14.models.ckb import Entity
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)


class ClaudeRelationExtractor:
    """LLM-based relation extraction using Claude.

    Implements RelationExtractorProtocol.
    Falls back to SimpleRelationExtractor on error.
    """

    def __init__(
        self,
        client: Any,  # anthropic.Anthropic
        model: str = "claude-sonnet-4-5-20250929",
        fallback_extractor: Any = None,
    ) -> None:
        self.client = client
        self.model = model
        self.fallback_extractor = fallback_extractor

    def extract_relations(
        self, entities: list[Entity], text: str, document_id: str
    ) -> list[dict[str, Any]]:
        """Extract relations between entities using Claude.

        Returns list of dicts with keys:
        - source_name: str
        - target_name: str
        - relation_type: str
        - confidence: float
        - evidence_text: str
        - prerequisite_strength: str | None
        """
        if not entities or not text.strip():
            return []

        # Build entity list for the prompt
        entity_list = "\n".join(
            f"- {e.canonical_name} ({e.entity_type.value if hasattr(e.entity_type, 'value') else e.entity_type}): "
            f"{e.definition or 'nessuna definizione'}"
            for e in entities
        )

        system_prompt = prompt_manager.get("relation_extraction", "system")
        user_prompt = prompt_manager.render(
            "relation_extraction",
            "user",
            entity_list=entity_list,
            text=text[:4000],
        )

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=4000,
                temperature=0.1,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )

            raw_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    raw_text += block.text

            # Validate entity names against provided entities
            entity_names = {e.canonical_name.lower() for e in entities}
            relations = self._parse_response(raw_text, entity_names)
            return relations

        except Exception as e:
            logger.warning(f"Claude relation extraction failed: {e}")
            if self.fallback_extractor:
                return self.fallback_extractor.extract_relations(entities, text, document_id)
            return []

    @staticmethod
    def _parse_response(text: str, valid_entity_names: set[str]) -> list[dict[str, Any]]:
        """Parse JSON response from Claude."""
        # Try to find JSON array in code blocks
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        if json_match:
            text = json_match.group(1)

        text = text.strip()

        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            logger.warning(f"Failed to parse relation extraction JSON: {text[:200]}")
            return []

        if not isinstance(result, list):
            return []

        valid_types = {
            "prerequisite",
            "part_of",
            "related_to",
            "uses",
            "example_of",
            "causes",
            "contrasts_with",
        }
        relations = []
        for item in result:
            if not isinstance(item, dict):
                continue
            if "source_name" not in item or "target_name" not in item:
                continue

            source_name = str(item["source_name"])
            target_name = str(item["target_name"])

            # Validate that referenced entities exist
            if (
                source_name.lower() not in valid_entity_names
                or target_name.lower() not in valid_entity_names
            ):
                continue

            relation_type = str(item.get("relation_type", "related_to"))
            if relation_type not in valid_types:
                relation_type = "related_to"

            prerequisite_strength = item.get("prerequisite_strength")
            if relation_type != "prerequisite":
                prerequisite_strength = None
            elif prerequisite_strength not in ("hard", "soft"):
                prerequisite_strength = "soft"

            relation = {
                "source_name": source_name,
                "target_name": target_name,
                "relation_type": relation_type,
                "confidence": max(0.0, min(1.0, float(item.get("confidence", 0.5)))),
                "evidence_text": str(item.get("evidence_text", "")),
                "prerequisite_strength": prerequisite_strength,
            }
            relations.append(relation)

        return relations
