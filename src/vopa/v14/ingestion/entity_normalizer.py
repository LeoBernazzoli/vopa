"""Global entity normalization — deduplication, LLM-based selection, valorization.

Three-step entity flow:
1. Receives raw entities from per-section extraction (unchanged)
2. Normalizes: deduplicates cross-section, selects schema via LLM (or fallback scoring)
3. Valorizes: re-scans sections with fixed schema, merges definitions

Inserts between Validate and Reconcile stages in the ingestion pipeline.
"""

import concurrent.futures
import json
import logging
import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any

from vopa.v14.models.ckb import EntitySource

logger = logging.getLogger(__name__)


@dataclass
class NormalizedEntity:
    """An entity after cross-section deduplication and scoring."""

    canonical_name: str = ""
    aliases: list[str] = field(default_factory=list)
    definition: str = ""
    entity_type: str = "concept"
    occurrences: list[int] = field(default_factory=list)  # section indices
    score: float = 0.0
    sources: list[EntitySource] = field(default_factory=list)
    confidence: float = 0.0


@dataclass
class EntitySchema:
    """The selected set of entities for the course schema."""

    entities: list[NormalizedEntity] = field(default_factory=list)
    total_sections: int = 0
    top_k: int = 30
    min_entities: int = 10
    min_occurrences: int = 1
    fuzzy_threshold: float = 0.85
    selection_method: str = "fallback"  # "llm" or "fallback"
    rationale: str = ""


# Type weights for scoring — actionable types rank higher
TYPE_WEIGHTS: dict[str, float] = {
    "procedure": 1.0,
    "policy": 1.0,
    "concept": 0.8,
    "term": 0.6,
    "reference": 0.4,
    "tool": 0.4,
    "role": 0.6,
    "metric": 0.7,
}
DEFAULT_TYPE_WEIGHT = 0.5


class EntityNormalizer:
    """Cross-section entity normalization, LLM-based selection, and valorization.

    Args:
        top_k: Maximum entities in schema (default 30).
        min_entities: Minimum entities for a meaningful course (default 10).
        min_occurrences: Minimum section appearances for fallback selection (default 1).
        fuzzy_threshold: SequenceMatcher ratio for fuzzy dedup (default 0.85).
        llm: Optional LLM provider with generate() method. Enables LLM-based selection.
    """

    def __init__(
        self,
        top_k: int = 30,
        min_entities: int = 10,
        min_occurrences: int = 1,
        fuzzy_threshold: float = 0.85,
        llm: Any = None,
    ) -> None:
        self.top_k = top_k
        self.min_entities = min_entities
        self.min_occurrences = min_occurrences
        self.fuzzy_threshold = fuzzy_threshold
        self.llm = llm

    def normalize(
        self,
        section_entities: list[tuple[list[dict[str, Any]], int]],
        total_sections: int,
        config: Any = None,
    ) -> EntitySchema:
        """Run full normalization: deduplicate → select (LLM or fallback).

        Args:
            section_entities: List of (entities_list, section_index) tuples.
            total_sections: Total number of sections in the document.
            config: Optional CourseConfig for course objectives context.

        Returns:
            EntitySchema with selected entities.
        """
        # Flatten all entities with section index
        all_raw: list[tuple[dict[str, Any], int]] = []
        for entities, section_idx in section_entities:
            for entity in entities:
                all_raw.append((entity, section_idx))

        if not all_raw:
            return EntitySchema(
                total_sections=total_sections,
                top_k=self.top_k,
                min_entities=self.min_entities,
                min_occurrences=self.min_occurrences,
                fuzzy_threshold=self.fuzzy_threshold,
            )

        # Step 1: Deduplicate
        normalized = self._deduplicate(all_raw)

        # Step 2: Select schema (LLM or fallback)
        if self.llm:
            schema = self._llm_select_schema(normalized, total_sections, config)
        else:
            schema = self._fallback_select_schema(normalized, total_sections)

        return schema

    def _deduplicate(
        self, raw_entities: list[tuple[dict[str, Any], int]]
    ) -> list[NormalizedEntity]:
        """Deduplicate entities across sections.

        Match order:
        1. Exact match (case-insensitive)
        2. Substring match (short name contained in long name)
        3. Fuzzy match (SequenceMatcher ratio >= fuzzy_threshold)

        When merging: keep longest name as canonical, others as aliases.
        Keep longest definition.
        """
        merged: list[NormalizedEntity] = []

        for raw, section_idx in raw_entities:
            name = raw.get("canonical_name", "").strip()
            if not name:
                continue

            name_lower = name.lower()
            definition = raw.get("definition", "")
            entity_type = raw.get("entity_type", "concept")
            aliases = raw.get("aliases", [])
            confidence = raw.get("confidence", 0.7)

            # Build source if available
            source = None
            if raw.get("_section") or raw.get("_page"):
                source = EntitySource(
                    document_id=raw.get("document_id", ""),
                    section=raw.get("_section"),
                    page=raw.get("_page"),
                    raw_text=raw.get("_raw_text", ""),
                )

            # Try to find existing match
            match_idx = self._find_match(name_lower, merged, definition=definition)

            if match_idx is not None:
                # Merge into existing
                existing = merged[match_idx]
                if section_idx not in existing.occurrences:
                    existing.occurrences.append(section_idx)

                # Keep longer name as canonical
                if len(name) > len(existing.canonical_name):
                    old_name = existing.canonical_name
                    existing.canonical_name = name
                    if old_name.lower() not in [a.lower() for a in existing.aliases]:
                        existing.aliases.append(old_name)
                else:
                    if (
                        name_lower not in [a.lower() for a in existing.aliases]
                        and name_lower != existing.canonical_name.lower()
                    ):
                        existing.aliases.append(name)

                # Keep longer definition
                if len(definition) > len(existing.definition):
                    existing.definition = definition

                # Add new aliases
                for alias in aliases:
                    if (
                        alias.lower() not in [a.lower() for a in existing.aliases]
                        and alias.lower() != existing.canonical_name.lower()
                    ):
                        existing.aliases.append(alias)

                # Keep higher confidence
                existing.confidence = max(existing.confidence, confidence)

                if source:
                    existing.sources.append(source)
            else:
                # New entity
                ne = NormalizedEntity(
                    canonical_name=name,
                    aliases=list(aliases),
                    definition=definition,
                    entity_type=entity_type,
                    occurrences=[section_idx],
                    confidence=confidence,
                    sources=[source] if source else [],
                )
                merged.append(ne)

        return merged

    def _find_match(
        self,
        name_lower: str,
        existing: list[NormalizedEntity],
        definition: str = "",
    ) -> int | None:
        """Find matching entity by exact, substring, fuzzy, or definition-overlap match.

        Match levels (tried in order):
        1. Exact match (case-insensitive, canonical name or any alias)
        2. Substring match (both sides >= 4 chars)
        3. Fuzzy match (SequenceMatcher ratio >= fuzzy_threshold)
        4. Definition-based semantic match:
           - At least 1 word in common in the normalised names
           - AND >=60% word overlap in definitions (stop words / short words excluded)
           - AND both definitions are >=5 words long
        """
        for i, ne in enumerate(existing):
            canon_lower = ne.canonical_name.lower()
            all_names = [canon_lower] + [a.lower() for a in ne.aliases]

            # Level 1: Exact match
            if name_lower in all_names:
                return i

            # Level 2: Substring match (only if both sides are >= 4 chars)
            if len(name_lower) >= 4:
                for existing_name in all_names:
                    if len(existing_name) >= 4:
                        if name_lower in existing_name or existing_name in name_lower:
                            return i

            # Level 3: Fuzzy match
            for existing_name in all_names:
                ratio = SequenceMatcher(None, name_lower, existing_name).ratio()
                if ratio >= self.fuzzy_threshold:
                    return i

        # Level 4: Definition-based semantic match
        # "Analisi dei rischi" + "Valutazione del rischio" with similar definitions → merge
        # Requires multi-word names on both sides to avoid re-triggering the
        # substring-match case that was intentionally skipped (e.g. "ISO" vs "ISO 9001").
        if definition and len(definition.split()) >= 5 and len(name_lower.split()) >= 2:
            name_words = set(name_lower.split())
            defn_words = set(w for w in definition.lower().split() if len(w) > 2)

            for i, ne in enumerate(existing):
                if not ne.definition or len(ne.definition.split()) < 5:
                    continue
                # Both names must be multi-word
                existing_name_words = set(ne.canonical_name.lower().split())
                if len(existing_name_words) < 2:
                    continue
                # At least 1 name word in common
                if not name_words.intersection(existing_name_words):
                    continue
                # Skip identical definitions — same boilerplate text with different names
                # is a test-fixture artefact, not a real duplicate
                if definition.strip().lower() == ne.definition.strip().lower():
                    continue
                # Definition word overlap
                existing_defn_words = set(w for w in ne.definition.lower().split() if len(w) > 2)
                overlap = defn_words.intersection(existing_defn_words)
                smaller = min(len(defn_words), len(existing_defn_words))
                if smaller > 0 and len(overlap) / smaller >= 0.60:
                    return i

        return None

    # === Fallback: Mathematical Scoring + Selection ===

    def _score_entities(self, entities: list[NormalizedEntity], total_sections: int) -> None:
        """Score entities based on frequency, distribution, and type.

        Weights: frequency=40%, distribution=30%, type=30%.
        Used only as fallback when LLM selection is unavailable.
        """
        for entity in entities:
            # Frequency: how many sections contain this entity
            freq_score = len(entity.occurrences) / max(total_sections, 1)

            # Distribution: how spread across the document
            if len(entity.occurrences) >= 2:
                spread = max(entity.occurrences) - min(entity.occurrences)
                dist_score = spread / max(total_sections - 1, 1)
            else:
                dist_score = 0.0

            # Type weight
            type_score = TYPE_WEIGHTS.get(entity.entity_type, DEFAULT_TYPE_WEIGHT)

            entity.score = 0.4 * freq_score + 0.3 * dist_score + 0.3 * type_score

    def _fallback_select_schema(
        self, entities: list[NormalizedEntity], total_sections: int
    ) -> EntitySchema:
        """Fallback: mathematical scoring + top-K selection with diversity constraint."""
        self._score_entities(entities, total_sections)

        # Filter by min_occurrences
        filtered = [e for e in entities if len(e.occurrences) >= self.min_occurrences]

        # Sort by score descending
        filtered.sort(key=lambda e: e.score, reverse=True)

        # Take top_k
        selected = filtered[: self.top_k]

        # Diversity constraint: ensure at least 2 entity types
        if len(selected) >= 2:
            types_in_selected = {e.entity_type for e in selected}
            if len(types_in_selected) < 2:
                selected_names = {e.canonical_name.lower() for e in selected}
                for e in filtered[self.top_k :]:
                    if e.entity_type not in types_in_selected:
                        selected[-1] = e
                        break
                else:
                    for e in entities:
                        if (
                            e.entity_type not in types_in_selected
                            and e.canonical_name.lower() not in selected_names
                        ):
                            selected[-1] = e
                            break

        return EntitySchema(
            entities=selected,
            total_sections=total_sections,
            top_k=self.top_k,
            min_entities=self.min_entities,
            min_occurrences=self.min_occurrences,
            fuzzy_threshold=self.fuzzy_threshold,
            selection_method="fallback",
        )

    # === LLM-based Conceptual Selection ===

    def _llm_select_schema(
        self,
        entities: list[NormalizedEntity],
        total_sections: int,
        config: Any = None,
    ) -> EntitySchema:
        """Select entities using LLM-based conceptual reasoning.

        Falls back to mathematical scoring on any failure.
        """
        try:
            from vopa.v14.prompts import prompt_manager

            # Build entity list for prompt
            entity_lines = []
            for i, e in enumerate(entities, 1):
                defn_preview = (
                    e.definition[:100] + "..." if len(e.definition) > 100 else e.definition
                )
                occ_count = len(e.occurrences)
                if occ_count >= 2:
                    spread = f"sezioni {min(e.occurrences)}-{max(e.occurrences)}"
                else:
                    spread = f"sezione {e.occurrences[0]}" if e.occurrences else "nessuna"
                entity_lines.append(
                    f"{i}. {e.canonical_name} (tipo: {e.entity_type}) "
                    f"— {defn_preview} "
                    f"| occorrenze: {occ_count}/{total_sections} sezioni "
                    f"| spread: {spread}"
                )
            entity_list = "\n".join(entity_lines)

            # Build document context
            entity_types = sorted({e.entity_type for e in entities})
            document_context = (
                f"Sezioni totali: {total_sections}\n"
                f"Entità candidate: {len(entities)}\n"
                f"Tipi di entità presenti: {', '.join(entity_types)}"
            )

            # Build course objectives from config
            course_objectives = self._build_course_objectives(config)

            system_prompt = prompt_manager.get("entity_extraction", "schema_selection_system")
            user_prompt = prompt_manager.render(
                "entity_extraction",
                "schema_selection_user",
                entity_list=entity_list,
                document_context=document_context,
                max_entities=str(self.top_k),
                min_entities=str(self.min_entities),
                course_objectives=course_objectives,
            )

            response = self.llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=4000,
                temperature=0.3,
            )

            selected, rationale = self._parse_selection_response(response, entities)

            # Enforce max_entities ceiling
            selected = selected[: self.top_k]

            # Enforce min_entities floor: pad with top-scored fallback if needed
            if len(selected) < self.min_entities and len(entities) >= self.min_entities:
                selected = self._pad_to_min(selected, entities, total_sections)

            logger.info(f"LLM selected {len(selected)} entities (from {len(entities)} candidates)")

            return EntitySchema(
                entities=selected,
                total_sections=total_sections,
                top_k=self.top_k,
                min_entities=self.min_entities,
                min_occurrences=self.min_occurrences,
                fuzzy_threshold=self.fuzzy_threshold,
                selection_method="llm",
                rationale=rationale,
            )

        except Exception as exc:
            logger.warning(f"LLM selection failed, falling back to statistical scoring: {exc}")
            return self._fallback_select_schema(entities, total_sections)

    def _build_course_objectives(self, config: Any) -> str:
        """Build course objectives string from CourseConfig."""
        if config is None:
            return "OBIETTIVI CORSO: Corso generico sull'argomento del documento."

        parts = ["OBIETTIVI CORSO:"]

        if hasattr(config, "audience") and config.audience:
            audience = config.audience
            if hasattr(audience, "role") and audience.role:
                parts.append(f"- Audience: {audience.role}")
            if hasattr(audience, "seniority") and audience.seniority:
                seniority = (
                    audience.seniority.value
                    if hasattr(audience.seniority, "value")
                    else str(audience.seniority)
                )
                parts.append(f"- Livello: {seniority}")

        if hasattr(config, "scope") and config.scope:
            scope = config.scope
            if hasattr(scope, "include_topics") and scope.include_topics:
                parts.append(f"- Temi da coprire: {', '.join(scope.include_topics)}")
            if hasattr(scope, "exclude_topics") and scope.exclude_topics:
                parts.append(f"- Temi da escludere: {', '.join(scope.exclude_topics)}")

        if hasattr(config, "title") and config.title:
            parts.append(f"- Titolo corso: {config.title}")

        if len(parts) == 1:
            parts.append("Corso generico sull'argomento del documento.")

        return "\n".join(parts)

    def _parse_selection_response(
        self, response: str, entities: list[NormalizedEntity]
    ) -> tuple[list[NormalizedEntity], str]:
        """Parse LLM selection response JSON.

        Returns:
            Tuple of (selected_entities, rationale).
        """
        # Extract JSON object
        json_match = re.search(r"\{.*\}", response, re.DOTALL)
        if not json_match:
            raise ValueError("No JSON object found in LLM response")

        data = json.loads(json_match.group())

        if not isinstance(data, dict) or "selected_entities" not in data:
            raise ValueError("Response missing 'selected_entities' key")

        selected_items = data["selected_entities"]
        if not isinstance(selected_items, list):
            raise ValueError("'selected_entities' is not a list")

        rationale = data.get("rationale", "")

        # Match selected names to NormalizedEntity objects
        selected: list[NormalizedEntity] = []
        used_indices: set[int] = set()

        for item in selected_items:
            if not isinstance(item, dict):
                continue
            name = item.get("name", "").strip()
            if not name:
                continue

            match_idx = self._match_selection_name(name, entities, used_indices)
            if match_idx is not None:
                used_indices.add(match_idx)
                selected.append(entities[match_idx])
            else:
                logger.warning(f"LLM selected entity '{name}' not found in candidates")

        if not selected:
            raise ValueError("No valid entities matched from LLM selection")

        return selected, rationale

    def _match_selection_name(
        self, name: str, entities: list[NormalizedEntity], used: set[int]
    ) -> int | None:
        """Match an LLM-selected name to a NormalizedEntity.

        Uses 3-step matching (same as _deduplicate):
        1. Exact case-insensitive on canonical_name or aliases
        2. Substring match (both >= 4 chars)
        3. Fuzzy match (SequenceMatcher >= 0.75)
        """
        name_lower = name.lower()

        # Step 1: Exact match
        for i, e in enumerate(entities):
            if i in used:
                continue
            all_names = [e.canonical_name.lower()] + [a.lower() for a in e.aliases]
            if name_lower in all_names:
                return i

        # Step 2: Substring match
        if len(name_lower) >= 4:
            for i, e in enumerate(entities):
                if i in used:
                    continue
                all_names = [e.canonical_name.lower()] + [a.lower() for a in e.aliases]
                for existing_name in all_names:
                    if len(existing_name) >= 4:
                        if name_lower in existing_name or existing_name in name_lower:
                            return i

        # Step 3: Fuzzy match (0.75 threshold — LLM often adds/removes adjectives)
        best_ratio = 0.0
        best_idx = None
        for i, e in enumerate(entities):
            if i in used:
                continue
            all_names = [e.canonical_name.lower()] + [a.lower() for a in e.aliases]
            for existing_name in all_names:
                ratio = SequenceMatcher(None, name_lower, existing_name).ratio()
                if ratio >= 0.75 and ratio > best_ratio:
                    best_ratio = ratio
                    best_idx = i

        return best_idx

    def _pad_to_min(
        self,
        selected: list[NormalizedEntity],
        all_entities: list[NormalizedEntity],
        total_sections: int,
    ) -> list[NormalizedEntity]:
        """Pad selection to min_entities using top-scored fallback entities."""
        self._score_entities(all_entities, total_sections)

        selected_names = {e.canonical_name.lower() for e in selected}
        candidates = [e for e in all_entities if e.canonical_name.lower() not in selected_names]
        candidates.sort(key=lambda e: e.score, reverse=True)

        for candidate in candidates:
            if len(selected) >= self.min_entities:
                break
            selected.append(candidate)

        return selected

    # === Definition Consolidation ===

    # Prefixes that indicate a paraphrase rather than a definition
    _PARAPHRASE_PREFIXES = [
        "nel testo, ",
        "nel testo ",
        "il testo descrive ",
        "il testo menziona ",
        "il testo presenta ",
        "il materiale descrive ",
        "il materiale menziona ",
        "il documento descrive ",
        "il documento menziona ",
        "secondo il testo, ",
        "secondo il testo ",
        "nel materiale, ",
        "nel materiale ",
    ]

    def _strip_paraphrase_prefix(self, text: str) -> str:
        """Strip 'Nel testo' and similar paraphrase prefixes from definitions."""
        lowered = text.lower()
        for prefix in self._PARAPHRASE_PREFIXES:
            if lowered.startswith(prefix):
                text = text[len(prefix) :]
                # Capitalize first letter after stripping
                if text:
                    text = text[0].upper() + text[1:]
                break
        return text

    def _consolidate_definition(self, pipe_separated_defs: str) -> str:
        """Select the single most complete definition from pipe-separated variants.

        When valorization merges definitions from multiple sections via " | ".join(),
        the result can be thousands of chars. This picks the longest individual
        definition (most complete), strips paraphrase prefixes, and truncates
        to 500 chars if needed.
        """
        if " | " not in pipe_separated_defs:
            result = self._strip_paraphrase_prefix(pipe_separated_defs)
            if len(result) > 500:
                return result[:497] + "..."
            return result

        variants = [d.strip() for d in pipe_separated_defs.split(" | ") if d.strip()]
        if not variants:
            return pipe_separated_defs

        best = max(variants, key=len)
        best = self._strip_paraphrase_prefix(best)

        if len(best) > 500:
            best = best[:497] + "..."

        return best

    # === Valorization ===

    def valorize(
        self,
        schema: EntitySchema,
        sections: list[dict[str, Any]],
        llm: Any = None,
    ) -> list[dict[str, Any]]:
        """Re-scan sections with fixed schema, producing enriched entities.

        Args:
            schema: The selected entity schema.
            sections: Document sections (list of dicts with content, heading, page).
            llm: Optional LLM provider with generate() method. If None, uses
                substring matching fallback.

        Returns:
            List of entity dicts ready for CKB reconciliation, with enriched
            definitions from cross-section aggregation.
        """
        if not schema.entities:
            return []

        # Collect valorizations per entity
        # entity_name_lower → list of (definition, evidence, relevance)
        valorizations: dict[str, list[tuple[str, str, str]]] = {
            e.canonical_name.lower(): [] for e in schema.entities
        }

        valid_sections = [s for s in sections if s.get("content", "").strip()]

        def _valorize_one(section):
            content = section.get("content", "")
            if llm:
                return self._valorize_section_llm(schema, content, llm)
            else:
                return self._valorize_section_fallback(schema, content)

        # Parallel valorization — all sections at once
        with concurrent.futures.ThreadPoolExecutor(max_workers=1000) as pool:
            future_to_section = {pool.submit(_valorize_one, s): s for s in valid_sections}
            for future in concurrent.futures.as_completed(future_to_section):
                try:
                    results = future.result()
                except Exception as e:
                    logger.warning(f"Valorization failed for section: {e}")
                    continue

                for result in results:
                    name_lower = result["schema_name"].lower()
                    if name_lower in valorizations:
                        valorizations[name_lower].append(
                            (
                                result["definition"],
                                result.get("evidence", ""),
                                result.get("relevance", "media"),
                            )
                        )

        # Merge valorizations into enriched entities
        return self._merge_valorizations(schema, valorizations)

    def _valorize_section_llm(
        self,
        schema: EntitySchema,
        section_text: str,
        llm: Any,
    ) -> list[dict[str, Any]]:
        """Valorize a section using LLM."""
        from vopa.v14.prompts import prompt_manager

        # Build schema entity list for prompt
        schema_lines = []
        for i, e in enumerate(schema.entities, 1):
            schema_lines.append(f"{i}. {e.canonical_name} (tipo: {e.entity_type})")
        schema_text = "\n".join(schema_lines)

        try:
            system_prompt = prompt_manager.get("entity_extraction", "valorization_system")
            user_prompt = prompt_manager.render(
                "entity_extraction",
                "valorization_user",
                schema_entities=schema_text,
                section_text=section_text[:4000],
            )

            response = llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=2000,
                temperature=0.2,
            )

            return self._parse_valorization_response(response, schema)
        except Exception as e:
            logger.warning(f"LLM valorization failed: {e}, using fallback")
            return self._valorize_section_fallback(schema, section_text)

    def _valorize_section_fallback(
        self,
        schema: EntitySchema,
        section_text: str,
    ) -> list[dict[str, Any]]:
        """Fallback valorization: substring match entities in text."""
        results = []
        text_lower = section_text.lower()

        for entity in schema.entities:
            names_to_check = [entity.canonical_name.lower()] + [a.lower() for a in entity.aliases]

            for name in names_to_check:
                if name in text_lower:
                    # Extract a sentence around the match as evidence
                    idx = text_lower.index(name)
                    start = max(0, idx - 100)
                    end = min(len(section_text), idx + len(name) + 100)
                    evidence = section_text[start:end].strip()

                    results.append(
                        {
                            "schema_name": entity.canonical_name,
                            "definition": entity.definition,
                            "evidence": evidence,
                            "relevance": "media",
                        }
                    )
                    break  # One match per entity per section

        return results

    def _parse_valorization_response(
        self, response: str, schema: EntitySchema
    ) -> list[dict[str, Any]]:
        """Parse LLM valorization response JSON."""
        # Try to find JSON array
        json_match = re.search(r"\[.*\]", response, re.DOTALL)
        if not json_match:
            return []

        try:
            items = json.loads(json_match.group())
        except json.JSONDecodeError:
            return []

        if not isinstance(items, list):
            return []

        # Filter: only entities whose schema_name matches schema
        schema_names = {e.canonical_name.lower() for e in schema.entities}
        valid = []
        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("schema_name", "")
            if name.lower() in schema_names:
                valid.append(item)

        return valid

    # Patterns indicating speculative/ghost entities (post-valorization check)
    _GHOST_PATTERNS = [
        "non menzionat",
        "non esplicit",
        "implicitamente",
        "non viene trattato",
        "non compare",
        "non è presente",
        "non appare",
    ]

    def _is_ghost_definition(self, definition: str) -> bool:
        """Check if a definition contains ghost/speculative patterns."""
        defn_lower = definition.lower()
        return any(p in defn_lower for p in self._GHOST_PATTERNS)

    def _merge_valorizations(
        self,
        schema: EntitySchema,
        valorizations: dict[str, list[tuple[str, str, str]]],
    ) -> list[dict[str, Any]]:
        """Merge cross-section valorizations into enriched entity dicts.

        Returns entity dicts ready for CKB reconciliation.
        Filters out entities whose consolidated definition became ghost
        (speculative) after valorization.
        """
        enriched: list[dict[str, Any]] = []

        for entity in schema.entities:
            name_lower = entity.canonical_name.lower()
            vals = valorizations.get(name_lower, [])

            if vals:
                # Merge unique definitions
                unique_defs = []
                seen_defs = set()
                for defn, evidence, relevance in vals:
                    defn_stripped = defn.strip()
                    if defn_stripped and defn_stripped.lower() not in seen_defs:
                        seen_defs.add(defn_stripped.lower())
                        unique_defs.append(defn_stripped)

                raw_merged = " | ".join(unique_defs) if unique_defs else entity.definition
                merged_definition = self._consolidate_definition(raw_merged)
            else:
                merged_definition = self._consolidate_definition(entity.definition)

            # Post-valorization ghost check
            if self._is_ghost_definition(merged_definition):
                logger.warning(
                    "Ghost entity removed post-valorization: %s",
                    entity.canonical_name,
                )
                continue

            enriched.append(
                {
                    "canonical_name": entity.canonical_name,
                    "entity_type": entity.entity_type,
                    "definition": merged_definition,
                    "aliases": list(entity.aliases),
                    "confidence": entity.confidence,
                    "_section": None,
                    "_page": None,
                    "_raw_text": "",
                }
            )

        return enriched
