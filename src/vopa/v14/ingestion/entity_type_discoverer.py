"""Entity Type Discovery — identifies domain-specific entity categories.

Analyzes a document sample + course configuration to produce custom
EntityTypeDefinition list. Replaces the hardcoded 8-type EntityType enum
with domain-appropriate categories for each CKB.

Usage:
    discoverer = EntityTypeDiscoverer(client=anthropic_client)
    definitions = discoverer.discover(
        sample_text="...",
        course_objective="Formazione sicurezza",
        audience_role="neo-assunti",
        audience_seniority="entry",
        focus_areas="normative, procedure",
        difficulty="base",
    )
    ckb.set_entity_type_definitions(definitions)
"""

import json
import logging
import re
from typing import Any

from vopa.v14.models.ckb import EntityTypeDefinition
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)

# Fallback entity types matching the original EntityType enum
DEFAULT_ENTITY_TYPES: list[EntityTypeDefinition] = [
    EntityTypeDefinition(
        name="concept",
        description="Concetto teorico, principio, framework",
        examples=["ISO 9001", "analisi dei rischi"],
        bloom_default="understand",
        teachability="alta",
        base_type="concept",
    ),
    EntityTypeDefinition(
        name="procedure",
        description="Processo, procedura operativa, workflow",
        examples=["audit interno", "procedura di evacuazione"],
        bloom_default="apply",
        teachability="alta",
        base_type="procedure",
    ),
    EntityTypeDefinition(
        name="term",
        description="Termine tecnico, definizione, acronimo",
        examples=["HACCP", "DPI"],
        bloom_default="remember",
        teachability="media",
        base_type="term",
    ),
    EntityTypeDefinition(
        name="role",
        description="Ruolo organizzativo, responsabilità",
        examples=["RSPP", "preposto"],
        bloom_default="understand",
        teachability="media",
        base_type="concept",
    ),
    EntityTypeDefinition(
        name="tool",
        description="Strumento, software, attrezzatura",
        examples=["estintore", "checklist"],
        bloom_default="apply",
        teachability="media",
        base_type="procedure",
    ),
    EntityTypeDefinition(
        name="policy",
        description="Normativa, regolamento, standard",
        examples=["D.Lgs 81/08", "GDPR"],
        bloom_default="understand",
        teachability="media",
        base_type="policy",
    ),
    EntityTypeDefinition(
        name="metric",
        description="Indicatore, KPI, misura",
        examples=["tasso di infortuni", "conformità %"],
        bloom_default="analyze",
        teachability="bassa",
        base_type="metric",
    ),
    EntityTypeDefinition(
        name="reference",
        description="Documento, riferimento esterno",
        examples=["norma UNI EN", "allegato A"],
        bloom_default="remember",
        teachability="bassa",
        base_type="term",
    ),
]

VALID_BLOOM_LEVELS = {"remember", "understand", "apply", "analyze", "evaluate", "create"}
VALID_TEACHABILITY = {"alta", "media", "bassa"}

# Maps bloom_default → base_type for EntityTypeDefinition inference.
BLOOM_TO_BASE_TYPE: dict[str, str] = {
    "remember": "term",
    "understand": "concept",
    "apply": "procedure",
    "analyze": "metric",
    "evaluate": "policy",
    "create": "procedure",
}


class EntityTypeDiscoverer:
    """Discovers domain-specific entity types from document samples.

    Uses LLM to analyze a text sample and course configuration,
    producing a list of EntityTypeDefinition tailored to the domain.
    Falls back to DEFAULT_ENTITY_TYPES on failure.
    """

    def __init__(
        self,
        client: Any,  # anthropic.Anthropic
        model: str = "claude-sonnet-4-5-20250929",
    ) -> None:
        self.client = client
        self.model = model

    def discover(
        self,
        sample_text: str,
        course_objective: str = "",
        audience_role: str = "",
        audience_seniority: str = "",
        focus_areas: str = "",
        difficulty: str = "",
    ) -> list[EntityTypeDefinition]:
        """Discover entity types from a document sample.

        Args:
            sample_text: First 2-3 pages of the document.
            course_objective: Course learning objective.
            audience_role: Target audience role description.
            audience_seniority: Target audience seniority level.
            focus_areas: Comma-separated focus areas.
            difficulty: Course difficulty level.

        Returns:
            List of EntityTypeDefinition (4-8 items).
            Falls back to DEFAULT_ENTITY_TYPES on LLM failure.
        """
        if not sample_text.strip():
            logger.warning("Empty sample text, using default entity types")
            return list(DEFAULT_ENTITY_TYPES)

        system_prompt = prompt_manager.get("entity_extraction", "discovery_system")
        user_prompt = prompt_manager.render(
            "entity_extraction",
            "discovery_user",
            sample_text=sample_text[:6000],
            course_objective=course_objective or "Formazione generale",
            audience_role=audience_role or "dipendente",
            audience_seniority=audience_seniority or "entry",
            focus_areas=focus_areas or "tutti gli argomenti",
            difficulty=difficulty or "base",
        )

        try:
            response = self.client.messages.create(
                model=self.model,
                max_tokens=2000,
                temperature=0.0,
                system=system_prompt,
                messages=[{"role": "user", "content": user_prompt}],
            )

            raw_text = ""
            for block in response.content:
                if hasattr(block, "text"):
                    raw_text += block.text

            definitions = self._parse_response(raw_text)
            definitions = self._enforce_bloom_diversity(definitions)
            if definitions:
                logger.info(
                    f"Discovered {len(definitions)} entity types: {[d.name for d in definitions]}"
                )
                return definitions

            logger.warning("Empty discovery result, using default entity types")
            return list(DEFAULT_ENTITY_TYPES)

        except Exception as e:
            logger.warning(f"Entity type discovery failed: {e}, using defaults")
            return list(DEFAULT_ENTITY_TYPES)

    @staticmethod
    def _parse_response(text: str) -> list[EntityTypeDefinition]:
        """Parse JSON response into EntityTypeDefinition list."""
        # Try to find JSON array in code blocks
        json_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", text, re.DOTALL)
        if json_match:
            text = json_match.group(1)

        text = text.strip()

        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            logger.warning(f"Failed to parse discovery JSON: {text[:200]}")
            return []

        if not isinstance(result, list):
            return []

        definitions: list[EntityTypeDefinition] = []
        for item in result:
            if not isinstance(item, dict):
                continue
            if "name" not in item or "description" not in item:
                continue

            # Validate and normalize
            bloom = str(item.get("bloom_default", "understand")).lower()
            if bloom not in VALID_BLOOM_LEVELS:
                bloom = "understand"

            teachability = str(item.get("teachability", "alta")).lower()
            if teachability not in VALID_TEACHABILITY:
                teachability = "alta"

            defn = EntityTypeDefinition(
                name=str(item["name"]).lower().replace(" ", "_"),
                description=str(item["description"]),
                examples=[str(e) for e in item.get("examples", [])],
                bloom_default=bloom,
                teachability=teachability,
                base_type=BLOOM_TO_BASE_TYPE.get(bloom, "concept"),
            )
            definitions.append(defn)

        # Enforce 4-8 range
        if len(definitions) < 2:
            return []  # Too few, treat as failed
        if len(definitions) > 8:
            definitions = definitions[:8]

        return definitions

    @staticmethod
    def _enforce_bloom_diversity(
        definitions: list[EntityTypeDefinition],
    ) -> list[EntityTypeDefinition]:
        """Ensure bloom_default diversity across entity type definitions.

        Target: at least 3 distinct bloom levels for 4+ types, 2 for 3 types.
        Uses keyword matching on definition names and descriptions to assign
        more appropriate bloom levels. Falls back to round-robin distribution
        when keyword matching alone doesn't produce sufficient diversity.
        """
        if len(definitions) < 3:
            return definitions

        min_distinct = 3 if len(definitions) >= 4 else 2

        bloom_values = {d.bloom_default for d in definitions}
        if len(bloom_values) >= min_distinct:
            return definitions  # Already diverse enough

        # Insufficient diversity — redistribute based on keywords
        keyword_rules: list[tuple[str, str, str]] = [
            (
                r"procedur|processo|metodo|pratic|tecnic|workflow|modal|fruiz|uso|applicaz",
                "apply",
                "procedure",
            ),
            (
                r"norm|standard|regola|politic|legge|decreto|valut|accord|tratt|patto",
                "evaluate",
                "policy",
            ),
            (
                r"misur|indicat|metric|kpi|dato|monitor|analis|stile|lessic|innov|confront|differ",
                "analyze",
                "metric",
            ),
            (
                r"termin|definiz|vocabol|glossar|sigla|acronim|contesto|stor|autor|biograf|event|cronolog|dat[aie]",
                "remember",
                "term",
            ),
        ]

        for defn in definitions:
            searchable = f"{defn.name} {defn.description}".lower()
            for pattern, bloom, base in keyword_rules:
                if re.search(pattern, searchable):
                    defn.bloom_default = bloom
                    defn.base_type = base
                    break

        # Check if keyword matching produced sufficient diversity
        bloom_values = {d.bloom_default for d in definitions}
        if len(bloom_values) >= min_distinct:
            return definitions

        # Fallback: force-assign underrepresented blooms to some definitions
        target_blooms = [
            ("remember", "term"),
            ("understand", "concept"),
            ("apply", "procedure"),
            ("analyze", "metric"),
            ("evaluate", "policy"),
        ]

        # Find which blooms are missing
        present = {d.bloom_default for d in definitions}
        missing = [(b, bt) for b, bt in target_blooms if b not in present]

        # Assign missing blooms to definitions that still have the majority bloom
        majority_bloom = max(
            present, key=lambda b: sum(1 for d in definitions if d.bloom_default == b)
        )
        majority_defs = [d for d in definitions if d.bloom_default == majority_bloom]

        for i, (bloom, base) in enumerate(missing):
            if i >= len(majority_defs):
                break
            majority_defs[i].bloom_default = bloom
            majority_defs[i].base_type = base

        # Final check — if still not enough, round-robin
        bloom_values = {d.bloom_default for d in definitions}
        if len(bloom_values) < min_distinct:
            fallback_cycle = [
                ("remember", "term"),
                ("understand", "concept"),
                ("apply", "procedure"),
                ("analyze", "metric"),
            ]
            for i, defn in enumerate(definitions):
                bloom, base = fallback_cycle[i % len(fallback_cycle)]
                defn.bloom_default = bloom
                defn.base_type = base

        return definitions
