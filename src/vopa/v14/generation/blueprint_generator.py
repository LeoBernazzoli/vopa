"""Phase 3: Blueprint Generation - Creates CourseBlueprint for admin approval.

This phase uses LLM calls for titles and narrative, but can work with
simple templates as fallback (no LLM required for basic operation).
"""

import logging
import re
from collections import Counter
from typing import Any, Callable, Optional, Protocol
from uuid import uuid4

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.llm.protocol import LLMProviderProtocol
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.blueprint import (
    CourseArc,
    CourseBlueprint,
    ModuleBlueprint,
    ObjectiveBlueprint,
    ResolvedScope,
)
from vopa.v14.models.enums import BloomLevel
from vopa.v14.generation.module_clusterer import ModuleCluster
from vopa.v14.generation.regeneration_prompting import append_regeneration_prompt_brief
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)


class BlueprintGenerator:
    """Generates CourseBlueprint from clusters + config.

    Works without LLM (uses templates) or with LLM for richer output.
    LLM calls: 2-3 when using LLM, 0 without.
    """

    MIN_OBJECTIVES_PER_MODULE = 3
    MAX_OBJECTIVES_PER_MODULE = 5
    MAX_OBJECTIVES_PER_ENTITY = 2

    def __init__(
        self,
        ckb: CompanyKnowledgeBase,
        llm: Optional[LLMProviderProtocol] = None,
    ) -> None:
        self.ckb = ckb
        self.llm = llm

    def generate(
        self,
        clusters: list[ModuleCluster],
        resolved_scope: ResolvedScope,
        config: CourseConfig,
    ) -> CourseBlueprint:
        """Generate a CourseBlueprint.

        Steps:
        1. Create module blueprints from clusters
        2. Generate titles (LLM or template)
        3. Generate objectives per module
        4. Generate course arc (LLM or template)
        5. Estimate durations
        """
        modules: list[ModuleBlueprint] = []
        total_entities = sum(len(c.entity_ids) for c in clusters)
        duration_per_entity = (
            config.structure.target_duration_minutes / max(total_entities, 1)
        )

        for i, cluster in enumerate(clusters):
            # Get entity names for this cluster
            entity_names = []
            for eid in cluster.entity_ids:
                entity = self.ckb.get_entity(eid)
                if entity:
                    entity_names.append(entity.canonical_name)

            # Generate title
            title = self._generate_title(entity_names, i + 1, config)

            # Generate objectives
            objectives = self._generate_objectives(
                cluster, entity_names, config
            )

            # Find relevant chunks
            chunk_ids = []
            for eid in cluster.entity_ids:
                for chunk in self.ckb.get_chunks_for_entity(eid):
                    if chunk.id not in chunk_ids:
                        chunk_ids.append(chunk.id)

            # Estimate duration
            est_duration = max(
                3, int(len(cluster.entity_ids) * duration_per_entity)
            )

            # Transition from previous
            intro = None
            if i > 0:
                prev_names = []
                for eid in clusters[i - 1].entity_ids:
                    e = self.ckb.get_entity(eid)
                    if e:
                        prev_names.append(e.canonical_name)
                intro = self._generate_transition(prev_names, entity_names, config)

            module = ModuleBlueprint(
                sequence_order=i + 1,
                title=title,
                entity_ids=cluster.entity_ids,
                objectives=objectives,
                prerequisite_module_ids=[
                    modules[idx].id
                    for idx in cluster.prerequisite_cluster_ids
                    if idx < len(modules)
                ],
                estimated_duration_minutes=est_duration,
                intro_from_previous=intro,
            )
            modules.append(module)

        # Generate course arc
        course_arc = self._generate_course_arc(modules, config)

        # Total duration
        total_duration = sum(m.estimated_duration_minutes for m in modules)

        blueprint = CourseBlueprint(
            course_config_id=config.id,
            resolved_scope=resolved_scope,
            estimated_duration_minutes=total_duration,
            modules=modules,
            course_arc=course_arc,
        )

        logger.info(
            f"Blueprint generated: {len(modules)} modules, "
            f"{total_duration} min estimated"
        )
        return blueprint

    @staticmethod
    def _sanitize_title(title: str) -> str:
        """Strip markdown formatting, quotes, double spaces, and noise from a title."""
        title = re.sub(r'[*#_`~]', '', title)
        title = title.strip().strip('"').strip("'").strip()
        # Collapse multiple spaces (entity names can have leading spaces)
        title = re.sub(r'\s+', ' ', title).strip()
        # If title starts with articles/pronouns that indicate it's a sentence fragment,
        # strip the leading article to get a cleaner noun phrase
        sentence_starters = ('I ', 'Il ', 'La ', 'Le ', 'Gli ', 'Lo ', 'Un ', 'Una ')
        for starter in sentence_starters:
            if title.startswith(starter) and len(title) > 40:
                # Long sentence-like title: truncate at first verb indicator
                # e.g. "I DPI nelle aree alimentari includono" → "DPI nelle aree alimentari"
                title = title[len(starter):]
                break
        # Truncate very long titles
        if len(title) > 50:
            # Find last space before char 50
            cut = title[:50].rfind(' ')
            title = title[:cut] if cut > 20 else title[:50]
        return title

    def _generate_title(
        self, entity_names: list[str], sequence: int, config: CourseConfig
    ) -> str:
        """Generate module title."""
        if not entity_names:
            return f"Modulo {sequence}"

        if self.llm:
            system_prompt = prompt_manager.get("blueprint", "title_system")
            user_prompt = prompt_manager.render(
                "blueprint", "title_user",
                concepts=", ".join(entity_names[:5]),
                context=config.title,
                language=config.language,
            )
            try:
                title = self.llm.generate(system_prompt, user_prompt, max_tokens=50).strip().strip('"')
                return self._sanitize_title(title)
            except Exception:
                pass

        # Template fallback — use smart title case that preserves acronyms
        def _smart_title(name: str) -> str:
            """Title-case a name while preserving all-uppercase tokens (acronyms)."""
            name = re.sub(r'\s+', ' ', name).strip()
            tokens = name.split()
            result = []
            for tok in tokens:
                # Preserve tokens that are already all-uppercase (acronyms like HACCP, DPI, CCP)
                if tok.isupper() and len(tok) >= 2:
                    result.append(tok)
                else:
                    result.append(tok.capitalize())
            return ' '.join(result)

        if len(entity_names) == 1:
            return self._sanitize_title(_smart_title(entity_names[0]))
        main = _smart_title(entity_names[0])
        second = _smart_title(entity_names[1])
        title = f"{main} e {second}" if len(entity_names) >= 2 else main
        return self._sanitize_title(title)

    def _generate_objectives(
        self,
        cluster: ModuleCluster,
        entity_names: list[str],
        config: CourseConfig,
    ) -> list[ObjectiveBlueprint]:
        """Generate learning objectives for a module.

        Assigns varied bloom levels to individual objectives based on entity
        type and position within the module, centered around the cluster's
        bloom_level.
        """
        bloom = cluster.bloom_level

        # Try LLM-based objective generation
        if self.llm and entity_names:
            try:
                objectives = self._generate_objectives_llm(cluster, entity_names, config, bloom)
                self._diversify_objective_blooms(objectives, cluster, config)
                objectives = self._cap_and_dedupe_objectives(objectives, cluster.entity_ids)
                return objectives
            except Exception:
                pass

        objectives = self._generate_objectives_template(cluster, bloom)
        self._diversify_objective_blooms(objectives, cluster, config)
        objectives = self._cap_and_dedupe_objectives(objectives, cluster.entity_ids)
        return objectives

    def _diversify_objective_blooms(
        self,
        objectives: list[ObjectiveBlueprint],
        cluster: ModuleCluster,
        config: CourseConfig,
    ) -> None:
        """Assign varied bloom levels to objectives within a module.

        Uses entity base_type to determine per-objective bloom, with the
        cluster bloom_level as a baseline. Objectives for terms get REMEMBER,
        procedures get APPLY, etc. This ensures assessment questions have
        cognitive variety.
        """
        if len(objectives) < 2:
            return

        bloom_order = list(BloomLevel)
        max_idx = bloom_order.index(config.structure.max_bloom_level)
        base_idx = bloom_order.index(cluster.bloom_level)

        base_type_bloom = {
            "term": BloomLevel.REMEMBER,
            "concept": BloomLevel.UNDERSTAND,
            "procedure": BloomLevel.APPLY,
            "metric": BloomLevel.ANALYZE,
            "policy": BloomLevel.EVALUATE,
        }

        for i, obj in enumerate(objectives):
            # Try entity-type-based bloom
            entity_bloom = None
            if obj.source_entity_ids:
                entity = self.ckb.get_entity(obj.source_entity_ids[0])
                if entity and entity.entity_type:
                    etype = entity.entity_type.value if hasattr(entity.entity_type, 'value') else str(entity.entity_type)
                    for defn in self.ckb.entity_type_definitions:
                        if defn.name == etype:
                            entity_bloom = base_type_bloom.get(defn.base_type)
                            break

            if entity_bloom:
                obj_idx = bloom_order.index(entity_bloom)
            else:
                # Position-based spread: first objectives lower, later ones higher
                fraction = i / max(len(objectives) - 1, 1)
                spread = min(2, max_idx - base_idx)
                offset = round(fraction * spread) - (spread // 2)
                obj_idx = max(0, min(base_idx + offset, max_idx))

            # Clamp to max_bloom_level
            obj.bloom_level = bloom_order[min(obj_idx, max_idx)]

    def _cap_and_dedupe_objectives(
        self,
        objectives: list[ObjectiveBlueprint],
        cluster_entity_ids: list[str],
    ) -> list[ObjectiveBlueprint]:
        """Cap and deduplicate objectives for a module.

        - If count <= MIN, return as-is
        - Dedupe by normalized statement
        - Max 2 objectives per entity, excess to overflow
        - Cap to MAX, pad from overflow if needed
        """
        if len(objectives) <= self.MIN_OBJECTIVES_PER_MODULE:
            return objectives

        # Dedupe by normalized statement (lowercase, strip punctuation)
        seen: set[str] = set()
        deduped: list[ObjectiveBlueprint] = []
        for obj in objectives:
            norm = re.sub(r'[^\w\s]', '', obj.statement.lower()).strip()
            if norm not in seen:
                seen.add(norm)
                deduped.append(obj)

        # Entity spread: max MAX_OBJECTIVES_PER_ENTITY per entity
        entity_counts: Counter[str] = Counter()
        kept: list[ObjectiveBlueprint] = []
        overflow: list[ObjectiveBlueprint] = []
        for obj in deduped:
            eid = obj.source_entity_ids[0] if obj.source_entity_ids else ""
            if eid and entity_counts[eid] >= self.MAX_OBJECTIVES_PER_ENTITY:
                overflow.append(obj)
            else:
                kept.append(obj)
                if eid:
                    entity_counts[eid] += 1

        # Cap to MAX, pad from overflow if under
        if len(kept) < self.MAX_OBJECTIVES_PER_MODULE and overflow:
            space = self.MAX_OBJECTIVES_PER_MODULE - len(kept)
            kept.extend(overflow[:space])

        return kept[:self.MAX_OBJECTIVES_PER_MODULE]

    def _generate_objectives_llm(
        self,
        cluster: ModuleCluster,
        entity_names: list[str],
        config: CourseConfig,
        bloom: BloomLevel,
    ) -> list[ObjectiveBlueprint]:
        """Generate objectives using LLM."""
        # Build context with entity definitions
        entity_info = []
        for eid in cluster.entity_ids:
            entity = self.ckb.get_entity(eid)
            if entity:
                entity_info.append(f"- {entity.canonical_name}: {entity.definition or 'N/A'}")

        system_prompt = prompt_manager.get("blueprint", "objectives_system")
        user_prompt = prompt_manager.render(
            "blueprint", "objectives_user",
            entity_info=chr(10).join(entity_info),
            bloom_level=bloom.value,
            audience_role=config.audience.role,
            audience_seniority=config.audience.seniority.value,
            language=config.language,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="blueprint_objectives",
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=1000)
        items = result.get("items", result) if isinstance(result, dict) else result

        if not isinstance(items, list):
            items = [items] if isinstance(items, dict) else []

        objectives: list[ObjectiveBlueprint] = []
        entity_ids = cluster.entity_ids

        for item in items:
            if not isinstance(item, dict) or "statement" not in item:
                continue
            idx = item.get("entity_id_index", 0)
            eid = entity_ids[idx] if 0 <= idx < len(entity_ids) else entity_ids[0]

            chunks = self.ckb.get_chunks_for_entity(eid)
            obj = ObjectiveBlueprint(
                statement=str(item["statement"]),
                bloom_level=bloom,
                source_entity_ids=[eid],
                source_chunk_ids=[c.id for c in chunks[:3]],
            )
            objectives.append(obj)

        # Fallback to template if LLM returned nothing
        if not objectives:
            return self._generate_objectives_template(cluster, bloom)

        return objectives

    def _generate_objectives_template(
        self, cluster: ModuleCluster, bloom: BloomLevel
    ) -> list[ObjectiveBlueprint]:
        """Generate objectives using templates (fallback).

        Objectives describe learner competencies (what the learner will be
        able to DO), not entity definitions. Each statement uses an action
        verb appropriate to the Bloom level and the entity type.
        """
        objectives: list[ObjectiveBlueprint] = []

        # Bloom-level action verbs indexed by entity type semantics
        bloom_verb_procedure = {
            BloomLevel.REMEMBER: "Descrivere le fasi di",
            BloomLevel.UNDERSTAND: "Spiegare come funziona",
            BloomLevel.APPLY: "Eseguire correttamente",
            BloomLevel.ANALYZE: "Valutare l'efficacia di",
            BloomLevel.EVALUATE: "Valutare criticamente",
            BloomLevel.CREATE: "Progettare una procedura per",
        }
        bloom_verb_concept = {
            BloomLevel.REMEMBER: "Riconoscere e definire",
            BloomLevel.UNDERSTAND: "Spiegare il significato di",
            BloomLevel.APPLY: "Applicare il concetto di",
            BloomLevel.ANALYZE: "Analizzare le implicazioni di",
            BloomLevel.EVALUATE: "Valutare l'utilizzo di",
            BloomLevel.CREATE: "Elaborare un approccio basato su",
        }
        bloom_verb_default = {
            BloomLevel.REMEMBER: "Identificare",
            BloomLevel.UNDERSTAND: "Comprendere",
            BloomLevel.APPLY: "Utilizzare",
            BloomLevel.ANALYZE: "Analizzare",
            BloomLevel.EVALUATE: "Valutare",
            BloomLevel.CREATE: "Progettare",
        }

        from vopa.v14.models.enums import EntityType

        for eid in cluster.entity_ids:
            entity = self.ckb.get_entity(eid)
            if not entity:
                continue

            # Choose verb template based on entity type
            if entity.entity_type in (EntityType.PROCEDURE, EntityType.POLICY):
                verb = bloom_verb_procedure.get(bloom, "Applicare")
            elif entity.entity_type in (EntityType.CONCEPT,):
                verb = bloom_verb_concept.get(bloom, "Comprendere")
            else:
                verb = bloom_verb_default.get(bloom, "Identificare")

            # Build action-oriented statement — no raw definition appended
            name = entity.canonical_name.strip()
            statement = f"{verb} {name}"

            chunks = self.ckb.get_chunks_for_entity(eid)
            chunk_ids = [c.id for c in chunks[:3]]

            obj = ObjectiveBlueprint(
                statement=statement,
                bloom_level=bloom,
                source_entity_ids=[eid],
                source_chunk_ids=chunk_ids,
            )
            objectives.append(obj)

        return objectives

    def _generate_transition(
        self,
        prev_names: list[str],
        next_names: list[str],
        config: CourseConfig | None = None,
    ) -> str:
        """Generate transition text between modules."""
        if self.llm and prev_names and next_names and config is not None:
            system_prompt = prompt_manager.get("blueprint", "transition_system")
            user_prompt = prompt_manager.render(
                "blueprint",
                "transition_user",
                previous_topics=", ".join(prev_names[:3]),
                next_topics=", ".join(next_names[:3]),
                audience_role=config.audience.role,
                audience_seniority=config.audience.seniority.value,
                language=config.language,
            )
            user_prompt = append_regeneration_prompt_brief(
                user_prompt,
                config,
                prompt_target="blueprint_transition",
            )
            try:
                result = self.llm.generate(system_prompt, user_prompt, max_tokens=120)
                if result and result.strip():
                    return result.strip().strip('"')
            except Exception:
                pass
        if prev_names and next_names:
            return (
                f"Ora che abbiamo visto {prev_names[0]}, "
                f"passiamo a {next_names[0]}..."
            )
        return ""

    def _generate_course_arc(
        self, modules: list[ModuleBlueprint], config: CourseConfig
    ) -> CourseArc:
        """Generate narrative arc for the course."""
        if self.llm:
            module_titles = [m.title for m in modules]
            system_prompt = prompt_manager.get("blueprint", "arc_system")
            user_prompt = prompt_manager.render(
                "blueprint", "arc_user",
                title=config.title,
                modules=", ".join(module_titles),
                audience_role=config.audience.role,
                audience_seniority=config.audience.seniority.value,
                language=config.language,
            )
            try:
                result = self.llm.generate(system_prompt, user_prompt, max_tokens=300)
                parts = result.strip().split("|")
                if len(parts) >= 3:
                    return CourseArc(
                        opening_hook=parts[0].strip(),
                        course_goal=parts[1].strip(),
                        closing_message=parts[2].strip(),
                    )
            except Exception:
                pass

        # Template fallback
        first_module = modules[0].title if modules else config.title
        return CourseArc(
            opening_hook=(
                f"Immagina il tuo primo giorno nel ruolo di {config.audience.role}. "
                f"Come ti sentiresti se dovessi affrontare una situazione complessa "
                f"senza sapere come comportarti?"
            ),
            course_goal=(
                f"Alla fine di questo corso, saprai tutto quello che serve su "
                f"{config.title}."
            ),
            closing_message=(
                f"Complimenti! Ora hai le conoscenze necessarie. "
                f"Mettile in pratica fin da subito."
            ),
        )
