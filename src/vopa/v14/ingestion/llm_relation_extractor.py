"""Model-agnostic LLM relation extractor using V14 prompt templates."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from vopa.v14.models.ckb import Entity
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)


class LLMRelationExtractor:
    """Relation extractor using any provider that implements generate()."""

    def __init__(
        self,
        llm: Any,
        fallback_extractor: Any = None,
    ) -> None:
        self.llm = llm
        self.fallback_extractor = fallback_extractor

    def extract_relations(
        self, entities: list[Entity], text: str, document_id: str
    ) -> list[dict[str, Any]]:
        if not entities or not text.strip():
            return []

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
            raw = self.llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=3000,
                temperature=0.1,
            )
            names = {e.canonical_name.lower() for e in entities}
            relations, parsed_ok = self._parse_response_with_status(raw, names)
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
                    max_tokens=3000,
                    temperature=0.0,
                )
                relations, _ = self._parse_response_with_status(raw, names)
            # If LLM returns syntactically valid but empty output, degrade gracefully.
            if not relations and self.fallback_extractor:
                return self.fallback_extractor.extract_relations(entities, text, document_id)
            return relations
        except Exception as exc:  # noqa: BLE001
            logger.warning("LLM relation extraction failed: %s", exc)
            if self.fallback_extractor:
                return self.fallback_extractor.extract_relations(entities, text, document_id)
            return []

    @staticmethod
    def _parse_response(text: str, valid_entity_names: set[str]) -> list[dict[str, Any]]:
        relations, _ = LLMRelationExtractor._parse_response_with_status(
            text,
            valid_entity_names,
        )
        return relations

    @staticmethod
    def _parse_response_with_status(
        text: str,
        valid_entity_names: set[str],
    ) -> tuple[list[dict[str, Any]], bool]:
        payload = LLMRelationExtractor._parse_json_payload(text)
        if payload is None:
            logger.warning("Failed to parse relation extraction JSON: %s", text.strip()[:200])
            return [], False

        if isinstance(payload, dict):
            wrapped = payload.get("relations") or payload.get("items")
            payload = wrapped if isinstance(wrapped, list) else payload

        if not isinstance(payload, list):
            return [], False

        valid_types = {
            "prerequisite",
            "part_of",
            "related_to",
            "uses",
            "example_of",
            "causes",
            "contrasts_with",
        }
        relations: list[dict[str, Any]] = []
        for item in payload:
            if not isinstance(item, dict):
                continue
            if "source_name" not in item or "target_name" not in item:
                continue

            source_name = str(item["source_name"])
            target_name = str(item["target_name"])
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

            try:
                confidence = float(item.get("confidence", 0.5))
            except (TypeError, ValueError):
                confidence = 0.5

            relations.append(
                {
                    "source_name": source_name,
                    "target_name": target_name,
                    "relation_type": relation_type,
                    "confidence": max(0.0, min(1.0, confidence)),
                    "evidence_text": str(item.get("evidence_text", "")),
                    "prerequisite_strength": prerequisite_strength,
                }
            )
        return relations, True

    @staticmethod
    def _parse_json_payload(text: str) -> Any | None:
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        cleaned = match.group(1) if match else text
        cleaned = cleaned.strip()

        candidates: list[str] = [cleaned]
        array_block = LLMRelationExtractor._extract_balanced_block(cleaned, "[", "]")
        if array_block:
            candidates.append(array_block)
        obj_block = LLMRelationExtractor._extract_balanced_block(cleaned, "{", "}")
        if obj_block:
            candidates.append(obj_block)

        seen: set[str] = set()
        for candidate in candidates:
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            for attempt in (
                candidate,
                LLMRelationExtractor._normalize_json_candidate(candidate),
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
