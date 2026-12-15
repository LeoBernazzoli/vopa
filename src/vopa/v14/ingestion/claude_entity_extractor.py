"""LLM-based entity extraction using Claude.

Implements EntityExtractorProtocol with structured JSON output.
Falls back to SimpleEntityExtractor on error.

Supports dynamic entity types from EntityTypeDiscoverer:
    extractor = ClaudeEntityExtractor(client=client)
    extractor.set_entity_types(ckb.entity_type_definitions)
"""

import json
import logging
import re
from typing import Any

from vopa.v14.models.ckb import EntityTypeDefinition
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)

# Default valid types (matching original EntityType enum)
DEFAULT_VALID_TYPES = {
    "concept",
    "procedure",
    "term",
    "role",
    "tool",
    "policy",
    "metric",
    "reference",
}


class ClaudeEntityExtractor:
    """LLM-based entity extraction using Claude.

    Implements EntityExtractorProtocol.
    Falls back to SimpleEntityExtractor on error.
    """

    def __init__(
        self,
        client: Any,  # anthropic.Anthropic
        model: str = "claude-sonnet-4-5-20250929",
        fallback_extractor: Any = None,
        max_entities_per_chunk: int = 8,
    ) -> None:
        self.client = client
        self.model = model
        self.fallback_extractor = fallback_extractor
        self.max_entities_per_chunk = max_entities_per_chunk
        self._entity_type_definitions: list[EntityTypeDefinition] | None = None

    def set_entity_types(self, definitions: list[EntityTypeDefinition]) -> None:
        """Set dynamic entity types for extraction.

        When set, uses the system_dynamic prompt with these types
        instead of the hardcoded system prompt.
        """
        self._entity_type_definitions = definitions

    def _build_system_prompt(self) -> str:
        """Build the system prompt, using dynamic types if available."""
        if self._entity_type_definitions:
            types_desc = self._format_entity_types(self._entity_type_definitions)
            return prompt_manager.render(
                "entity_extraction",
                "system_dynamic",
                entity_types_with_descriptions=types_desc,
            )
        return prompt_manager.get("entity_extraction", "system")

    def _get_valid_types(self) -> set[str]:
        """Get the set of valid entity type names."""
        if self._entity_type_definitions:
            return {d.name for d in self._entity_type_definitions}
        return DEFAULT_VALID_TYPES

    def _get_default_type(self) -> str:
        """Get the default entity type for fallback."""
        if self._entity_type_definitions:
            return self._entity_type_definitions[0].name
        return "concept"

    @staticmethod
    def _format_entity_types(definitions: list[EntityTypeDefinition]) -> str:
        """Format entity type definitions for prompt injection."""
        lines = []
        for d in definitions:
            examples = ", ".join(f'"{e}"' for e in d.examples[:3])
            lines.append(f"- {d.name}: {d.description} (es. {examples})")
        return "\n".join(lines)

    def extract_entities(self, text: str, section: str, document_id: str) -> list[dict[str, Any]]:
        """Extract entities from text using Claude.

        Returns list of dicts with keys:
        - canonical_name: str
        - entity_type: str
        - definition: str
        - aliases: list[str]
        - confidence: float
        """
        if not text.strip():
            return []

        system_prompt = self._build_system_prompt()
        user_prompt = prompt_manager.render(
            "entity_extraction", "user", section=section, text=text[:4000]
        )

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=2000,
                temperature=0.1,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )

            raw_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    raw_text += block.text

            entities = self._parse_response(
                raw_text, self._get_valid_types(), self._get_default_type()
            )
            # Truncate to max_entities_per_chunk, keeping highest confidence first
            if len(entities) > self.max_entities_per_chunk:
                entities.sort(key=lambda e: e.get("confidence", 0), reverse=True)
                entities = entities[: self.max_entities_per_chunk]
            return entities

        except Exception as e:
            logger.warning(f"Claude entity extraction failed: {e}")
            if self.fallback_extractor:
                return self.fallback_extractor.extract_entities(text, section, document_id)
            return []

    @staticmethod
    def _parse_response(
        text: str,
        valid_types: set[str] = DEFAULT_VALID_TYPES,
        default_type: str = "concept",
    ) -> list[dict[str, Any]]:
        """Parse JSON response from Claude."""
        # Try to find JSON array in code blocks
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        if json_match:
            text = json_match.group(1)

        text = text.strip()

        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            logger.warning(f"Failed to parse entity extraction JSON: {text[:200]}")
            return []

        if not isinstance(result, list):
            return []

        # Validate and normalize each entity
        entities = []
        for item in result:
            if not isinstance(item, dict):
                continue
            if "canonical_name" not in item:
                continue

            entity = {
                "canonical_name": str(item["canonical_name"]),
                "entity_type": str(item.get("entity_type", default_type)),
                "definition": str(item.get("definition", "")),
                "aliases": [str(a) for a in item.get("aliases", []) if isinstance(a, str)],
                "confidence": float(item.get("confidence", 0.5)),
            }

            # Validate entity type
            if entity["entity_type"] not in valid_types:
                entity["entity_type"] = default_type

            # Clamp confidence
            entity["confidence"] = max(0.0, min(1.0, entity["confidence"]))

            entities.append(entity)

        return entities
