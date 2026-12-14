"""Model-agnostic LLM entity extractor using V14 prompt templates."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from vopa.v14.models.ckb import EntityTypeDefinition
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)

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


class LLMEntityExtractor:
    """Entity extractor using any provider that implements generate()."""

    def __init__(
        self,
        llm: Any,
        fallback_extractor: Any = None,
        max_entities_per_chunk: int = 15,
    ) -> None:
        self.llm = llm
        self.fallback_extractor = fallback_extractor
        self.max_entities_per_chunk = max_entities_per_chunk
        self._entity_type_definitions: list[EntityTypeDefinition] | None = None

    def set_entity_types(self, definitions: list[EntityTypeDefinition]) -> None:
        self._entity_type_definitions = definitions

    def _build_system_prompt(self) -> str:
        if self._entity_type_definitions:
            types_desc = self._format_entity_types(self._entity_type_definitions)
            return prompt_manager.render(
                "entity_extraction",
                "system_dynamic",
                entity_types_with_descriptions=types_desc,
            )
        return prompt_manager.get("entity_extraction", "system")

    def _get_valid_types(self) -> set[str]:
        if self._entity_type_definitions:
            return {d.name for d in self._entity_type_definitions}
        return DEFAULT_VALID_TYPES

    def _get_default_type(self) -> str:
        if self._entity_type_definitions:
            return self._entity_type_definitions[0].name
        return "concept"

    @staticmethod
    def _format_entity_types(definitions: list[EntityTypeDefinition]) -> str:
        lines = []
        for d in definitions:
            examples = ", ".join(f'"{e}"' for e in d.examples[:3])
            lines.append(f"- {d.name}: {d.description} (es. {examples})")
        return "\n".join(lines)

    def extract_entities(self, text: str, section: str, document_id: str) -> list[dict[str, Any]]:
        if not text.strip():
            return []

        system_prompt = self._build_system_prompt()
        user_prompt = prompt_manager.render(
            "entity_extraction",
            "user",
            section=section,
            text=text[:4000],
        )

        try:
            raw = self.llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=2000,
                temperature=0.1,
            )
            entities, parsed_ok = self._parse_response_with_status(
                raw,
                self._get_valid_types(),
                self._get_default_type(),
            )
            # Retry once with explicit format correction only when parsing fails.
            if not parsed_ok and raw.strip():
                repair_prompt = (
                    f"{user_prompt}\n\n"
                    "Il tuo output precedente NON era JSON valido. "
                    "Rispondi ORA SOLO con un array JSON valido. "
                    "Niente markdown, niente testo extra."
                )
                raw = self.llm.generate(
                    system_prompt=system_prompt,
                    user_prompt=repair_prompt,
                    max_tokens=2000,
                    temperature=0.0,
                )
                entities, _ = self._parse_response_with_status(
                    raw,
                    self._get_valid_types(),
                    self._get_default_type(),
                )
            if len(entities) > self.max_entities_per_chunk:
                entities.sort(key=lambda e: e.get("confidence", 0), reverse=True)
                entities = entities[: self.max_entities_per_chunk]
            # If LLM returns syntactically valid but empty output, degrade gracefully.
            if not entities and self.fallback_extractor:
                return self.fallback_extractor.extract_entities(text, section, document_id)
            return entities
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM entity extraction failed: %s", exc)
            if self.fallback_extractor:
                return self.fallback_extractor.extract_entities(text, section, document_id)
            return []

    @staticmethod
    def _parse_response(
        text: str,
        valid_types: set[str] = DEFAULT_VALID_TYPES,
        default_type: str = "concept",
    ) -> list[dict[str, Any]]:
        entities, _ = LLMEntityExtractor._parse_response_with_status(
            text,
            valid_types,
            default_type,
        )
        return entities

    @staticmethod
    def _parse_response_with_status(
        text: str,
        valid_types: set[str] = DEFAULT_VALID_TYPES,
        default_type: str = "concept",
    ) -> tuple[list[dict[str, Any]], bool]:
        payload = LLMEntityExtractor._parse_json_payload(text)
        if payload is None:
            logger.warning("Failed to parse entity extraction JSON: %s", text.strip()[:200])
            return [], False

        if isinstance(payload, dict):
            wrapped = payload.get("entities") or payload.get("items")
            payload = wrapped if isinstance(wrapped, list) else payload

        if not isinstance(payload, list):
            return [], False

        entities: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict) or "canonical_name" not in item:
                continue
            try:
                confidence = float(item.get("confidence", 0.5))
            except (TypeError, ValueError):
                confidence = 0.5

            aliases_value = item.get("aliases", [])
            aliases = aliases_value if isinstance(aliases_value, list) else []

            entity = {
                "canonical_name": str(item["canonical_name"]),
                "entity_type": str(item.get("entity_type", default_type)),
                "definition": str(item.get("definition", "")),
                "aliases": [str(a) for a in aliases if isinstance(a, str)],
                "confidence": confidence,
                "rationale": str(item.get("rationale", "")),
            }
            if entity["entity_type"] not in valid_types:
                entity["entity_type"] = default_type
            entity["confidence"] = max(0.0, min(1.0, entity["confidence"]))
            entities.append(entity)
        return entities, True

    @staticmethod
    def _parse_json_payload(text: str) -> Any | None:
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        cleaned = match.group(1) if match else text
        cleaned = cleaned.strip()

        candidates: list[str] = [cleaned]
        array_block = LLMEntityExtractor._extract_balanced_block(cleaned, "[", "]")
        if array_block:
            candidates.append(array_block)
        obj_block = LLMEntityExtractor._extract_balanced_block(cleaned, "{", "}")
        if obj_block:
            candidates.append(obj_block)

        seen: set[str] = set()
        for candidate in candidates:
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            for attempt in (
                candidate,
                LLMEntityExtractor._normalize_json_candidate(candidate),
            ):
                try:
                    return json.loads(attempt)
                except json.JSONDecodeError:
                    continue
        return None

    @staticmethod
    def _normalize_json_candidate(candidate: str) -> str:
        normalized = (
            candidate.replace("\u201c", '"')
            .replace("\u201d", '"')
            .replace("\u2018", "'")
            .replace("\u2019", "'")
            .replace("\u00a0", " ")
        )
        return re.sub(r",(\s*[}\]])", r"\1", normalized)

    @staticmethod
    def _extract_balanced_block(text: str, opener: str, closer: str) -> str | None:
        start = text.find(opener)
        if start < 0:
            return None

        depth = 0
        in_string = False
        escaped = False
        for idx in range(start, len(text)):
            ch = text[idx]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue

            if ch == '"':
                in_string = True
            elif ch == opener:
                depth += 1
            elif ch == closer:
                depth -= 1
                if depth == 0:
                    return text[start : idx + 1]
        return None
