"""Phase 4: Skeleton Generation - Creates conversation skeletons for each module.

V15: Knowledge-first beats with content_points, topic, bloom_level.
No agent_directive, no interaction/voice fields — those belong in VoiceRenderer.
"""

import logging
import re
from collections import Counter
from typing import Any

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.beat_identity import assign_stable_beat_ids
from vopa.v14.generation.module_clusterer import TopicGroup
from vopa.v14.generation.output_profiles import get_profile
from vopa.v14.generation.regeneration_prompting import append_regeneration_prompt_brief
from vopa.v14.llm.protocol import LLMProviderProtocol
from vopa.v14.models.blueprint import ModuleBlueprint, ObjectiveBlueprint
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.enums import (
    BeatType,
    BloomLevel,
    CheckFrequency,
    FallbackApproach,
    InteractionLevel,
    MisconceptionCategory,
    VerificationMethod,
)
from vopa.v14.models.runtime import (
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseModule,
    FallbackExplanation,
    Misconception,
    ModuleObjective,
    RetrievalContext,
)
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)


class SkeletonGenerator:
    """Generates conversation skeletons for course modules.

    V15: Produces knowledge-first beats (topic, content_points, bloom_level).
    No voice/delivery fields (agent_directive, interaction).

    LLM calls: 1-2 per module (or 0 with template fallback).
    """

    # Maps entity type → content type key for beat sequence selection.
    ENTITY_TYPE_CONTENT_MAP: dict[str, str] = {
        "procedure": "procedure",
        "tool": "procedure",
        "concept": "concept",
        "term": "term",
        "reference": "term",
        "role": "concept",
        "policy": "concept",
        "metric": "concept",
    }

    # Per-content-type beat sequence templates.
    CONTENT_TYPE_BEATS: dict[str, list[str]] = {
        "procedure": ["teach", "example", "check"],
        "concept": ["teach", "example", "check"],
        "term": ["teach", "check"],
        "default": ["teach", "example", "check"],
    }

    # Maximum entities per TEACH beat — groups with more are split.
    MAX_ENTITIES_PER_TEACH = 3

    # Maximum EXAMPLE beats per topic group.
    MAX_EXAMPLES_PER_GROUP = 2

    # Diversified fallback approaches cycle.
    FALLBACK_APPROACHES = [
        FallbackApproach.ANALOGY,
        FallbackApproach.SIMPLIFICATION,
        FallbackApproach.EXAMPLE,
        FallbackApproach.CONTRAST,
    ]

    # Misconception categories for rotation.
    MISCONCEPTION_CATEGORIES = [
        MisconceptionCategory.TERMINOLOGY_CONFUSION,
        MisconceptionCategory.OVERSIMPLIFICATION,
        MisconceptionCategory.PRIOR_KNOWLEDGE_INTERFERENCE,
        MisconceptionCategory.PROCEDURAL_ERRORS,
        MisconceptionCategory.CAUSAL_MISATTRIBUTION,
    ]

    def __init__(
        self,
        ckb: CompanyKnowledgeBase,
        llm: LLMProviderProtocol | None = None,
    ) -> None:
        self.ckb = ckb
        self.llm = llm

    def _bloom_for_beat_type(
        self,
        beat_type: BeatType,
        config: CourseConfig,
        module_bloom: BloomLevel | None = None,
    ) -> BloomLevel:
        """Determine Bloom level for module-level beat types.

        Respects output_format bloom_range when available.
        When module_bloom is provided, adjusts beat levels:
        - PRACTICE: at least at module level
        - HOOK: bumped to UNDERSTAND if module >= APPLY
        - RECAP: bumped to UNDERSTAND if module >= ANALYZE
        """
        profile = get_profile(config.output_format)
        bloom_range = profile.get("bloom_range", [])
        bloom_order = list(BloomLevel)

        # Parse bloom_range list into min/max indices
        range_indices = []
        for b_str in bloom_range:
            try:
                range_indices.append(bloom_order.index(BloomLevel(b_str)))
            except (ValueError, KeyError):
                pass

        if range_indices:
            min_idx = min(range_indices)
            max_idx = max(range_indices)
        else:
            min_idx = 0
            max_idx = len(bloom_order) - 1

        # Default Bloom per beat type
        defaults = {
            BeatType.HOOK: BloomLevel.REMEMBER,
            BeatType.PRACTICE: BloomLevel.APPLY,
            BeatType.RECAP: BloomLevel.REMEMBER,
        }

        default = defaults.get(beat_type, BloomLevel.UNDERSTAND)

        # Adjust based on module's dominant bloom level
        if module_bloom is not None:
            module_idx = bloom_order.index(module_bloom)
            default_idx = bloom_order.index(default)
            if beat_type == BeatType.PRACTICE:
                # Practice should be at least at module level
                default = bloom_order[max(default_idx, module_idx)]
            elif beat_type == BeatType.HOOK:
                # Bump hook if module is >= APPLY
                if module_idx >= bloom_order.index(BloomLevel.APPLY):
                    default = bloom_order[
                        max(default_idx, bloom_order.index(BloomLevel.UNDERSTAND))
                    ]
            elif beat_type == BeatType.RECAP:
                # Bump recap if module is >= ANALYZE
                if module_idx >= bloom_order.index(BloomLevel.ANALYZE):
                    default = bloom_order[
                        max(default_idx, bloom_order.index(BloomLevel.UNDERSTAND))
                    ]

        # Clamp to bloom_range
        default_idx = bloom_order.index(default)
        clamped_idx = max(min_idx, min(default_idx, max_idx))
        return bloom_order[clamped_idx]

    def _content_type_for_group(self, entity_ids: list[str]) -> str:
        """Determine the dominant content type from entity IDs."""
        type_counts: Counter[str] = Counter()
        for eid in entity_ids:
            entity = self.ckb.get_entity(eid)
            if entity and entity.entity_type:
                etype = (
                    entity.entity_type.value
                    if hasattr(entity.entity_type, "value")
                    else str(entity.entity_type)
                )
                content_type = self.ENTITY_TYPE_CONTENT_MAP.get(etype, "default")
                type_counts[content_type] += 1

        if not type_counts:
            return "default"

        return type_counts.most_common(1)[0][0]

    def _determine_content_type(self, blueprint: ModuleBlueprint) -> str:
        """Determine the dominant content type from entity types in the module."""
        return self._content_type_for_group(blueprint.entity_ids)

    def generate_module(
        self,
        module_blueprint: ModuleBlueprint,
        config: CourseConfig,
        module_index: int,
        total_modules: int,
        topic_groups: list[TopicGroup] | None = None,
    ) -> CourseModule:
        """Generate a complete CourseModule from a ModuleBlueprint.

        Args:
            module_blueprint: The module blueprint to generate from.
            config: Course configuration.
            module_index: 0-indexed position of this module.
            total_modules: Total number of modules in the course.
            topic_groups: Pre-computed topic groups from clusterer.
                If None, uses the module's entity_ids as a single group.
        """
        # Gather entity info
        entity_names = []
        entity_definitions = {}
        for eid in module_blueprint.entity_ids:
            entity = self.ckb.get_entity(eid)
            if entity:
                entity_names.append(entity.canonical_name)
                entity_definitions[entity.canonical_name] = entity.definition or ""

        # Build retrieval context
        retrieval = self._build_retrieval_context(module_blueprint)

        # Generate objectives
        objectives = self._convert_objectives(module_blueprint.objectives)

        # If no topic groups provided, create a default single group
        if topic_groups is None:
            topic_groups = [
                TopicGroup(
                    entity_ids=list(module_blueprint.entity_ids),
                    topic_label=module_blueprint.title,
                    dominant_bloom=BloomLevel.UNDERSTAND,
                )
            ]

        # Get output profile beat sequence
        profile = get_profile(config.output_format)
        beat_sequence = profile.get(
            "beat_sequence", ["hook", "teach", "example", "check", "practice", "recap"]
        )

        # Generate conversation skeleton
        skeleton = self._generate_skeleton(
            module_blueprint,
            config,
            entity_names,
            entity_definitions,
            topic_groups,
            beat_sequence,
        )

        # Predict misconceptions
        misconceptions = self._predict_misconceptions(
            module_blueprint, config, entity_names, entity_definitions
        )

        # Generate fallback explanations
        fallbacks = self._generate_fallbacks(module_blueprint, entity_names)

        # Transitions
        transition_in = module_blueprint.intro_from_previous
        transition_out = None
        if module_index < total_modules - 1:
            transition_out = prompt_manager.get("skeleton", "transition_out_default")

        module = CourseModule(
            id=module_blueprint.id,
            sequence_order=module_blueprint.sequence_order,
            title=module_blueprint.title,
            estimated_duration_minutes=module_blueprint.estimated_duration_minutes,
            retrieval_context=retrieval,
            objectives=objectives,
            skeleton=skeleton,
            transition_in=transition_in,
            transition_out=transition_out,
            anticipated_misconceptions=misconceptions,
            fallbacks=fallbacks,
        )
        assign_stable_beat_ids(module)

        return module

    def _build_retrieval_context(self, blueprint: ModuleBlueprint) -> RetrievalContext:
        """Build retrieval keys for the CKB."""
        primary_entity_ids = blueprint.entity_ids
        context_entity_ids = []

        for eid in blueprint.entity_ids:
            for rel in self.ckb.get_relations_for_entity(eid):
                other_id = (
                    rel.target_entity_id if rel.source_entity_id == eid else rel.source_entity_id
                )
                if other_id not in primary_entity_ids and other_id not in context_entity_ids:
                    context_entity_ids.append(other_id)

        primary_chunk_ids = []
        supporting_chunk_ids = []
        for eid in primary_entity_ids:
            chunks = self.ckb.get_chunks_for_entity(eid)
            for chunk in chunks:
                if chunk.id not in primary_chunk_ids:
                    primary_chunk_ids.append(chunk.id)

        for eid in context_entity_ids[:5]:
            chunks = self.ckb.get_chunks_for_entity(eid)
            for chunk in chunks:
                if chunk.id not in primary_chunk_ids and chunk.id not in supporting_chunk_ids:
                    supporting_chunk_ids.append(chunk.id)

        return RetrievalContext(
            primary_entity_ids=primary_entity_ids,
            context_entity_ids=context_entity_ids[:10],
            primary_chunk_ids=primary_chunk_ids,
            supporting_chunk_ids=supporting_chunk_ids[:5],
        )

    # Italian infinitive verbs commonly found at the start of objective statements.
    INFINITIVE_VERBS = [
        "descrivere",
        "spiegare",
        "analizzare",
        "identificare",
        "riassumere",
        "confrontare",
        "valutare",
        "illustrare",
        "elencare",
        "definire",
        "applicare",
        "dimostrare",
        "comprendere",
        "pianificare",
        "progettare",
    ]

    def _strip_leading_infinitive(self, statement: str) -> str:
        """Strip the leading infinitive verb from a statement to avoid double-verb prompts."""
        if not statement:
            return statement
        first_word = statement.split()[0].lower() if statement.split() else ""
        if first_word in self.INFINITIVE_VERBS:
            return statement[len(first_word) :].strip()
        return statement

    def _convert_objectives(self, blueprints: list[ObjectiveBlueprint]) -> list[ModuleObjective]:
        """Convert blueprint objectives to runtime objectives."""
        return [
            ModuleObjective(
                id=obj.id,
                statement=obj.statement,
                bloom_level=obj.bloom_level,
                entity_ids=obj.source_entity_ids,
                verification_method=VerificationMethod.QUESTION,
                verification_prompt=prompt_manager.render(
                    "skeleton",
                    "verification_prompt",
                    statement=self._strip_leading_infinitive(obj.statement),
                ),
                success_criteria=prompt_manager.render(
                    "skeleton",
                    "success_criteria",
                    statement=obj.statement,
                ),
            )
            for obj in blueprints
        ]

    def _generate_skeleton(
        self,
        blueprint: ModuleBlueprint,
        config: CourseConfig,
        entity_names: list[str],
        entity_definitions: dict[str, str],
        topic_groups: list[TopicGroup],
        beat_sequence: list[str],
    ) -> ConversationSkeleton:
        """Generate the conversation skeleton with V15 knowledge-first beats.

        Beats are generated per topic group. Module-level beats (hook, practice,
        recap) wrap the per-group beats. Beat count target: 8-15 per module.
        """
        content_type = self._determine_content_type(blueprint)

        # Try LLM-enhanced content points
        llm_content = None
        if self.llm and entity_names:
            try:
                llm_content = self._generate_content_points_llm(
                    blueprint, config, entity_names, entity_definitions
                )
            except Exception:
                logger.warning("LLM content points failed, using template")

        # Compute module-level dominant bloom from topic groups
        module_bloom: BloomLevel | None = None
        if topic_groups:
            bloom_order = list(BloomLevel)
            module_bloom = max(
                (g.dominant_bloom for g in topic_groups),
                key=lambda b: bloom_order.index(b),
            )

        beats: list[Beat] = []
        seq = 0

        # Hook beat (if in beat_sequence)
        if "hook" in beat_sequence and config.structure.module_format.include_hook:
            hook_content = self._build_hook_content(entity_names, blueprint.entity_ids, llm_content)
            beats.append(
                Beat(
                    sequence=seq,
                    type=BeatType.HOOK,
                    topic=entity_names[0] if entity_names else "Introduzione",
                    bloom_level=self._bloom_for_beat_type(
                        BeatType.HOOK, config, module_bloom=module_bloom
                    ),
                    estimated_duration_seconds=30,
                    entity_ids=blueprint.entity_ids[:2],
                    chunk_ids=[],
                    content_points=hook_content,
                )
            )
            seq += 1

        # Per-group beats (with sub-group splitting for large groups)
        for group_idx, group in enumerate(topic_groups):
            group_entities = []
            group_chunk_ids = []
            for eid in group.entity_ids:
                entity = self.ckb.get_entity(eid)
                if entity:
                    group_entities.append(entity)
                    for chunk in self.ckb.get_chunks_for_entity(eid)[:1]:
                        if chunk.id not in group_chunk_ids:
                            group_chunk_ids.append(chunk.id)

            if not group_entities:
                continue

            # Determine per-group content type and allowed beats
            group_content_type = self._content_type_for_group(group.entity_ids)
            group_allowed = self.CONTENT_TYPE_BEATS.get(
                group_content_type, self.CONTENT_TYPE_BEATS["default"]
            )

            # Split large groups into sub-groups of MAX_ENTITIES_PER_TEACH
            sub_groups = self._split_entity_group(group_entities)
            example_count = 0

            for sub_idx, sub_entities in enumerate(sub_groups):
                sub_entity_ids = [e.id for e in sub_entities]
                sub_chunk_ids = []
                for e in sub_entities:
                    for chunk in self.ckb.get_chunks_for_entity(e.id)[:1]:
                        if chunk.id not in sub_chunk_ids:
                            sub_chunk_ids.append(chunk.id)

                # TEACH beat
                if "teach" in beat_sequence:
                    teach_content = self._build_teach_content(
                        sub_entities, sub_chunk_ids, llm_content
                    )
                    teach_duration = max(90, len(sub_entities) * 40)
                    teach_beat = Beat(
                        sequence=seq,
                        type=BeatType.TEACH,
                        topic=group.topic_label,
                        bloom_level=group.dominant_bloom,
                        estimated_duration_seconds=teach_duration,
                        entity_ids=sub_entity_ids,
                        chunk_ids=sub_chunk_ids,
                        content_points=teach_content,
                    )
                    beats.append(teach_beat)
                    seq += 1

                # EXAMPLE beat
                allowed = set(beat_sequence) & set(group_allowed)
                wants_example = (
                    ("example" in allowed or "demo" in allowed)
                    and example_count < self.MAX_EXAMPLES_PER_GROUP
                    and (len(sub_groups) <= 2 or sub_idx % 2 == 0)
                )
                if wants_example:
                    has_content = any(e.definition and len(e.definition) > 20 for e in sub_entities)
                    if has_content:
                        example_content = self._build_example_content(
                            sub_entities, config, llm_content
                        )
                        beats.append(
                            Beat(
                                sequence=seq,
                                type=BeatType.EXAMPLE,
                                topic=group.topic_label,
                                bloom_level=group.dominant_bloom,
                                estimated_duration_seconds=60,
                                entity_ids=sub_entity_ids,
                                chunk_ids=sub_chunk_ids,
                                content_points=example_content,
                            )
                        )
                        seq += 1
                        example_count += 1

                # CHECK beat
                if "check" in allowed:
                    should_check = (
                        config.voice.interaction_level == InteractionLevel.HIGH
                        or (
                            config.voice.interaction_level == InteractionLevel.MEDIUM
                            and group_idx % 2 == 0
                        )
                        or config.structure.module_format.check_frequency
                        == CheckFrequency.PER_CONCEPT
                    )
                    if should_check:
                        primary = sub_entities[0]
                        # Find the teach beat and its content_points for linking
                        linked_teach_id = None
                        teach_content_points: list[str] = []
                        for b in reversed(beats):
                            if b.type == BeatType.TEACH:
                                linked_teach_id = b.id
                                teach_content_points = [cp.point for cp in b.content_points]
                                break

                        check_data = self._generate_check_question(
                            primary, teach_content_points, group.dominant_bloom, config
                        )

                        beats.append(
                            Beat(
                                sequence=seq,
                                type=BeatType.CHECK,
                                topic=group.topic_label,
                                bloom_level=group.dominant_bloom,
                                estimated_duration_seconds=45,
                                entity_ids=sub_entity_ids,
                                chunk_ids=sub_chunk_ids,
                                question=check_data["question"],
                                expected_answer=check_data["expected_answer"],
                                wrong_answer_patterns=check_data["wrong_answer_patterns"],
                                linked_teach_beat_id=linked_teach_id,
                            )
                        )
                        seq += 1

        # PRACTICE beat
        if "practice" in beat_sequence:
            include_practice = (
                config.structure.module_format.include_practice
                and entity_names
                and content_type != "term"
            )
            if include_practice:
                primary_name = entity_names[0]
                # Collect teach content_points for practice scenario context
                all_teach_points: list[str] = []
                for b in beats:
                    if b.type == BeatType.TEACH:
                        all_teach_points.extend(cp.point for cp in b.content_points)

                practice_data = self._generate_practice_scenario(
                    entity_names,
                    entity_definitions,
                    all_teach_points,
                    module_bloom or BloomLevel.APPLY,
                    config,
                )
                beats.append(
                    Beat(
                        sequence=seq,
                        type=BeatType.PRACTICE,
                        topic=f"Pratica: {primary_name}",
                        bloom_level=self._bloom_for_beat_type(
                            BeatType.PRACTICE, config, module_bloom=module_bloom
                        ),
                        estimated_duration_seconds=120,
                        entity_ids=blueprint.entity_ids[:3],
                        chunk_ids=[],
                        scenario=practice_data["scenario"],
                        task=practice_data["task"],
                        success_criteria=practice_data["success_criteria"],
                    )
                )
                seq += 1

        # RECAP beat
        if "recap" in beat_sequence and config.structure.module_format.include_recap:
            # Collect all teach content_points from this module
            all_teach_points: list[str] = []
            for b in beats:
                if b.type == BeatType.TEACH:
                    all_teach_points.extend(cp.point for cp in b.content_points)

            recap_content = self._generate_recap_content(
                entity_names,
                entity_definitions,
                blueprint.entity_ids,
                all_teach_points,
                config,
            )
            beats.append(
                Beat(
                    sequence=seq,
                    type=BeatType.RECAP,
                    topic="Riassunto",
                    bloom_level=self._bloom_for_beat_type(
                        BeatType.RECAP, config, module_bloom=module_bloom
                    ),
                    estimated_duration_seconds=30,
                    entity_ids=blueprint.entity_ids,
                    chunk_ids=[],
                    content_points=recap_content,
                )
            )
            seq += 1

        return ConversationSkeleton(beats=beats)

    @staticmethod
    def _sanitize_content(text: str) -> str:
        """Sanitize raw text that may contain OCR/layout artifacts.

        Removes excessive newlines, typographic spaces, and detects raw
        layout text (>5 newlines in 200 chars → truncate and flag).
        """
        if not text:
            return text

        # Replace bullet/block characters from PDF extraction (■ ▪ ▸ ► ● ○ ◆ ◇ ▶ ◾ ◽ ▫ □)
        text = re.sub(r"[■▪▸►●○◆◇▶◾◽▫□▮▯▰▱◼◻⬛⬜⯀]", "", text)

        # Replace typographic spaces (en-space, em-space, thin-space, etc.)
        text = re.sub(r"[\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u00a0]", " ", text)

        # Collapse 3+ consecutive newlines to double newline
        text = re.sub(r"\n{3,}", "\n\n", text)

        # Collapse isolated single newlines (layout breaks, not paragraph)
        # Heuristic: \n not preceded/followed by \n → likely layout break
        text = re.sub(r"(?<!\n)\n(?!\n)", " ", text)

        # Collapse multiple spaces
        text = re.sub(r"  +", " ", text)

        # Strip leading/trailing whitespace
        text = text.strip()

        return text

    def _build_hook_content(
        self,
        entity_names: list[str],
        entity_ids: list[str],
        llm_content: dict | None,
    ) -> list[ContentPoint]:
        """Build content points for the HOOK beat."""
        # Get primary chunk for grounding
        primary_chunk_id = None
        if entity_ids:
            chunks = self.ckb.get_chunks_for_entity(entity_ids[0])
            primary_chunk_id = chunks[0].id if chunks else None

        if llm_content and "hook" in llm_content:
            return [
                ContentPoint(
                    point=llm_content["hook"],
                    entity_ids=entity_ids[:2],
                    source_chunk_id=primary_chunk_id,
                )
            ]

        name = entity_names[0] if entity_names else "il tema"
        return [
            ContentPoint(
                point=f"Apri con una domanda coinvolgente su {name} collegata all'esperienza del learner.",
                entity_ids=entity_ids[:2],
                source_chunk_id=primary_chunk_id,
            )
        ]

    def _build_teach_content(
        self,
        group_entities: list,
        group_chunk_ids: list[str],
        llm_content: dict | None,
    ) -> list[ContentPoint]:
        """Build content points for a TEACH beat from entity definitions + chunks."""
        content_points: list[ContentPoint] = []

        for entity in group_entities:
            # Try LLM content first
            if llm_content:
                key = f"teach_{entity.canonical_name}"
                if key in llm_content:
                    # Attach primary chunk_id so LLM content is also grounded
                    llm_chunks = self.ckb.get_chunks_for_entity(entity.id)
                    llm_primary_chunk_id = llm_chunks[0].id if llm_chunks else None
                    content_points.append(
                        ContentPoint(
                            point=llm_content[key],
                            entity_ids=[entity.id],
                            source_chunk_id=llm_primary_chunk_id,
                        )
                    )
                    continue

            # Template fallback: use definition + chunk content.
            # Always attach the primary chunk_id so content_points are grounded.
            chunks = self.ckb.get_chunks_for_entity(entity.id)
            primary_chunk_id = chunks[0].id if chunks else None

            if entity.definition:
                defn = self._sanitize_content(entity.definition)
                content_points.append(
                    ContentPoint(
                        point=f"{entity.canonical_name}: {defn}",
                        entity_ids=[entity.id],
                        source_chunk_id=primary_chunk_id,
                    )
                )
            else:
                content_points.append(
                    ContentPoint(
                        point=f"Spiega {entity.canonical_name} in modo chiaro e accessibile.",
                        entity_ids=[entity.id],
                        source_chunk_id=primary_chunk_id,
                    )
                )

            # Add a second chunk-grounded point with raw excerpt if available
            if chunks:
                chunk = chunks[0]
                sanitized = self._sanitize_content(chunk.content[:200])
                if sanitized and len(sanitized) >= 20:
                    content_points.append(
                        ContentPoint(
                            point=sanitized,
                            source_chunk_id=chunk.id,
                            entity_ids=[entity.id],
                        )
                    )

        return content_points

    def _build_example_content(
        self,
        group_entities: list,
        config: CourseConfig,
        llm_content: dict | None,
    ) -> list[ContentPoint]:
        """Build content points for an EXAMPLE beat."""
        content_points: list[ContentPoint] = []
        primary = group_entities[0]
        chunks = self.ckb.get_chunks_for_entity(primary.id)
        primary_chunk_id = chunks[0].id if chunks else None

        if llm_content:
            key = f"example_{primary.canonical_name}"
            if key in llm_content:
                content_points.append(
                    ContentPoint(
                        point=llm_content[key],
                        entity_ids=[primary.id],
                        source_chunk_id=primary_chunk_id,
                    )
                )
                return content_points

        audience_role = config.audience.role or "learner"
        content_points.append(
            ContentPoint(
                point=f"Esempio pratico di {primary.canonical_name} adatto al contesto del {audience_role}.",
                entity_ids=[primary.id],
                source_chunk_id=primary_chunk_id,
            )
        )
        return content_points

    def _split_entity_group(self, entities: list) -> list[list]:
        """Split a group of entities into sub-groups of MAX_ENTITIES_PER_TEACH.

        Groups with <= MAX_ENTITIES_PER_TEACH entities are returned as-is.
        """
        cap = self.MAX_ENTITIES_PER_TEACH
        if len(entities) <= cap:
            return [entities]
        return [entities[i : i + cap] for i in range(0, len(entities), cap)]

    @staticmethod
    def diversify_module_patterns(
        modules: list,
        min_distinct: int = 3,
        profile_beats: set[str] | None = None,
    ) -> None:
        """Ensure at least *min_distinct* beat patterns across modules.

        Applies deterministic, non-invasive mutations to duplicate-pattern
        modules. No-op if len(modules) < 4 or already diverse enough.

        Args:
            modules: List of CourseModule objects (mutated in place).
            min_distinct: Minimum number of distinct beat patterns desired.
            profile_beats: Set of beat type strings from the active profile.
                Used to preserve EXAMPLE beats when profile includes "example".
        """
        if len(modules) < 4:
            return

        if profile_beats is None:
            profile_beats = set()

        def _pattern_key(mod) -> tuple:
            return tuple((b.type.value, b.bloom_level.value) for b in mod.skeleton.beats)

        # Check current diversity
        patterns = [_pattern_key(m) for m in modules]
        if len(set(patterns)) >= min_distinct:
            return

        bloom_order = list(BloomLevel)

        # Mutation functions — each returns True if it mutated
        def bump_check_bloom(mod) -> bool:
            """Bump the last CHECK beat's bloom level by 1."""
            for b in reversed(mod.skeleton.beats):
                if b.type == BeatType.CHECK:
                    idx = bloom_order.index(b.bloom_level)
                    if idx < len(bloom_order) - 1:
                        b.bloom_level = bloom_order[idx + 1]
                        return True
                    break
            return False

        def bump_teach_bloom(mod) -> bool:
            """Bump the first TEACH beat's bloom level by 1."""
            for b in mod.skeleton.beats:
                if b.type == BeatType.TEACH:
                    idx = bloom_order.index(b.bloom_level)
                    if idx < len(bloom_order) - 1:
                        b.bloom_level = bloom_order[idx + 1]
                        return True
                    break
            return False

        def bump_example_bloom(mod) -> bool:
            """Bump the first EXAMPLE beat's bloom level by 1."""
            for b in mod.skeleton.beats:
                if b.type == BeatType.EXAMPLE:
                    idx = bloom_order.index(b.bloom_level)
                    if idx < len(bloom_order) - 1:
                        b.bloom_level = bloom_order[idx + 1]
                        return True
                    break
            return False

        def swap_example_check(mod) -> bool:
            """Replace the last EXAMPLE beat with a CHECK beat."""
            example_beats = [b for b in mod.skeleton.beats if b.type == BeatType.EXAMPLE]
            if "example" in profile_beats and len(example_beats) <= 1:
                return False
            for i in range(len(mod.skeleton.beats) - 1, -1, -1):
                if mod.skeleton.beats[i].type == BeatType.EXAMPLE:
                    mod.skeleton.beats[i].type = BeatType.CHECK
                    return True
            return False

        def add_bridge_beat(mod) -> bool:
            """Add a BRIDGE beat between the last teach and check."""
            if "bridge" not in profile_beats:
                return False
            for i in range(len(mod.skeleton.beats) - 1):
                if (
                    mod.skeleton.beats[i].type == BeatType.TEACH
                    and i + 1 < len(mod.skeleton.beats)
                    and mod.skeleton.beats[i + 1].type == BeatType.CHECK
                ):
                    bridge = Beat(
                        sequence=mod.skeleton.beats[i].sequence + 1,
                        type=BeatType.BRIDGE,
                        topic=mod.skeleton.beats[i].topic,
                        bloom_level=mod.skeleton.beats[i].bloom_level,
                        estimated_duration_seconds=30,
                        entity_ids=mod.skeleton.beats[i].entity_ids[:1],
                        chunk_ids=[],
                    )
                    mod.skeleton.beats.insert(i + 1, bridge)
                    for j, b in enumerate(mod.skeleton.beats):
                        b.sequence = j
                    return True
            return False

        mutations = [
            bump_check_bloom,
            bump_teach_bloom,
            bump_example_bloom,
            swap_example_check,
            add_bridge_beat,
        ]

        # Iteratively mutate duplicate-pattern modules until diverse enough.
        # Skip the first module with each pattern (keep as baseline).
        seen_patterns: set[tuple] = set()
        mut_idx = 0
        for i, mod in enumerate(modules):
            if patterns[i] not in seen_patterns:
                seen_patterns.add(patterns[i])
                continue  # first occurrence — keep as-is

            # This module has a duplicate pattern — try mutations
            for attempt in range(len(mutations)):
                fn = mutations[(mut_idx + attempt) % len(mutations)]
                if fn(mod):
                    new_pattern = _pattern_key(mod)
                    patterns[i] = new_pattern
                    seen_patterns.add(new_pattern)
                    break
            mut_idx += 1

            # Stop if diverse enough
            if len(seen_patterns) >= min_distinct:
                break

        # Safety guard: ensure at least 1 EXAMPLE beat per module if profile requires it
        if "example" in profile_beats:
            for mod in modules:
                has_example = any(b.type == BeatType.EXAMPLE for b in mod.skeleton.beats)
                if not has_example:
                    # Find a CHECK beat to convert back to EXAMPLE
                    check_beats = [b for b in mod.skeleton.beats if b.type == BeatType.CHECK]
                    if len(check_beats) > 1:
                        check_beats[-1].type = BeatType.EXAMPLE

    def _generate_practice_scenario(
        self,
        entity_names: list[str],
        entity_definitions: dict[str, str],
        teach_content_points: list[str],
        bloom_level: BloomLevel,
        config: CourseConfig,
    ) -> dict[str, str]:
        """Generate a practice scenario.

        Uses LLM if available, falls back to template.
        Returns dict with scenario, task, success_criteria.
        """
        if self.llm and entity_names:
            try:
                return self._generate_practice_scenario_llm(
                    entity_names,
                    entity_definitions,
                    teach_content_points,
                    bloom_level,
                    config,
                )
            except Exception:
                logger.warning("LLM practice scenario failed, using template")

        return self._generate_practice_scenario_template(
            entity_names[0] if entity_names else "il tema"
        )

    def _generate_practice_scenario_llm(
        self,
        entity_names: list[str],
        entity_definitions: dict[str, str],
        teach_content_points: list[str],
        bloom_level: BloomLevel,
        config: CourseConfig,
    ) -> dict[str, str]:
        """Generate practice scenario via LLM."""
        entity_info = "\n".join(
            f"- {name}: {entity_definitions.get(name, 'N/A')[:100]}" for name in entity_names[:4]
        )
        teach_summary = "\n".join(teach_content_points[:5]) if teach_content_points else "N/A"

        system_prompt = prompt_manager.get("skeleton", "practice_scenario_system")
        user_prompt = prompt_manager.render(
            "skeleton",
            "practice_scenario_user",
            entity_info=entity_info,
            teach_content=teach_summary,
            bloom_level=bloom_level.value,
            audience_role=config.audience.role,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="skeleton_practice",
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=500)
        if not isinstance(result, dict):
            raise ValueError("Invalid practice scenario from LLM")

        scenario = str(result.get("scenario", "")).strip()[:300]
        if len(scenario) < 30:
            raise ValueError("Practice scenario too short")

        return {
            "scenario": scenario,
            "task": str(
                result.get("task", "Applica quello che hai imparato per risolvere lo scenario.")
            )[:150],
            "success_criteria": str(
                result.get("success_criteria", "Il learner applica correttamente i concetti.")
            )[:150],
        }

    @staticmethod
    def _generate_practice_scenario_template(primary_name: str) -> dict[str, str]:
        """Generate practice scenario using template (fallback)."""
        return {
            "scenario": f"Immagina una situazione reale che riguarda {primary_name}. Come la gestiresti?",
            "task": f"Applica quello che hai imparato su {primary_name} per risolvere lo scenario.",
            "success_criteria": f"Il learner applica correttamente i concetti di {primary_name}.",
        }

    def _generate_recap_content(
        self,
        entity_names: list[str],
        entity_definitions: dict[str, str],
        entity_ids: list[str],
        teach_content_points: list[str],
        config: CourseConfig,
    ) -> list[ContentPoint]:
        """Generate recap content points.

        Uses LLM if available, falls back to template.
        """
        if self.llm and entity_names:
            try:
                return self._generate_recap_content_llm(
                    entity_names,
                    entity_definitions,
                    entity_ids,
                    teach_content_points,
                    config,
                )
            except Exception:
                logger.warning("LLM recap content failed, using template")

        return self._generate_recap_content_template(entity_names, entity_ids)

    def _generate_recap_content_llm(
        self,
        entity_names: list[str],
        entity_definitions: dict[str, str],
        entity_ids: list[str],
        teach_content_points: list[str],
        config: CourseConfig,
    ) -> list[ContentPoint]:
        """Generate recap content via LLM."""
        entity_info = "\n".join(
            f"- {name}: {entity_definitions.get(name, 'N/A')[:100]}" for name in entity_names[:6]
        )
        teach_summary = "\n".join(teach_content_points[:8]) if teach_content_points else "N/A"

        system_prompt = prompt_manager.get("skeleton", "recap_system")
        user_prompt = prompt_manager.render(
            "skeleton",
            "recap_user",
            entity_info=entity_info,
            teach_content=teach_summary,
            audience_role=config.audience.role,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="skeleton_recap",
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=500)
        items = result.get("recap_points", result) if isinstance(result, dict) else result
        if not isinstance(items, list) or not items:
            raise ValueError("No recap points from LLM")

        content_points = []
        for i, point in enumerate(items[:5]):
            point_str = str(point).strip()
            if len(point_str) < 5:
                continue
            eid_list = [entity_ids[i]] if i < len(entity_ids) else []
            # Attach source chunk for grounding
            chunk_id = None
            if eid_list:
                eid_chunks = self.ckb.get_chunks_for_entity(eid_list[0])
                chunk_id = eid_chunks[0].id if eid_chunks else None
            content_points.append(
                ContentPoint(point=point_str, entity_ids=eid_list, source_chunk_id=chunk_id)
            )

        if not content_points:
            raise ValueError("All recap points too short")
        return content_points

    @staticmethod
    def _generate_recap_content_template(
        entity_names: list[str],
        entity_ids: list[str],
    ) -> list[ContentPoint]:
        """Generate recap content using template (fallback)."""
        return [
            ContentPoint(
                point=f"Punto chiave: {name}",
                entity_ids=[entity_ids[i]] if i < len(entity_ids) else [],
            )
            for i, name in enumerate(entity_names[:5])
        ]

    def _generate_check_question(
        self,
        entity: Any,
        teach_content_points: list[str],
        bloom_level: BloomLevel,
        config: CourseConfig,
    ) -> dict[str, Any]:
        """Generate a check question for the entity.

        Uses LLM if available, falls back to template.
        Returns dict with question, expected_answer, wrong_answer_patterns.
        """
        if self.llm:
            try:
                return self._generate_check_question_llm(
                    entity, teach_content_points, bloom_level, config
                )
            except Exception:
                logger.warning("LLM check question failed, using template")

        return self._generate_check_question_template(entity)

    def _generate_check_question_llm(
        self,
        entity: Any,
        teach_content_points: list[str],
        bloom_level: BloomLevel,
        config: CourseConfig,
    ) -> dict[str, Any]:
        """Generate check question via LLM."""
        content_summary = "\n".join(teach_content_points[:5]) if teach_content_points else "N/A"

        system_prompt = prompt_manager.get("skeleton", "check_question_system")
        user_prompt = prompt_manager.render(
            "skeleton",
            "check_question_user",
            entity_name=entity.canonical_name,
            entity_definition=(entity.definition or "")[:200],
            teach_content=content_summary,
            bloom_level=bloom_level.value,
            audience_role=config.audience.role,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="skeleton_check",
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=500)
        if not isinstance(result, dict) or "question" not in result:
            raise ValueError("Invalid check question from LLM")

        question = str(result["question"]).strip()
        if len(question) < 10:
            raise ValueError("Check question too short")

        expected = str(result.get("expected_answer", ""))
        if not expected:
            expected = f"Il learner menziona correttamente {entity.canonical_name}"

        wrong_patterns = []
        for wp in result.get("wrong_answer_patterns", []):
            if isinstance(wp, dict):
                wrong_patterns.append(
                    {
                        "pattern": str(wp.get("pattern", "")),
                        "misconception": str(wp.get("misconception", "terminology_confusion")),
                    }
                )
        if not wrong_patterns:
            wrong_patterns = [
                {
                    "pattern": f"confonde {entity.canonical_name} con altro",
                    "misconception": "terminology_confusion",
                }
            ]

        return {
            "question": question,
            "expected_answer": expected,
            "wrong_answer_patterns": wrong_patterns,
        }

    def _generate_check_question_template(self, entity: Any) -> dict[str, Any]:
        """Generate check question using template (fallback)."""
        question = prompt_manager.render(
            "skeleton",
            "check_interaction_prompt",
            entity_name=entity.canonical_name,
        )
        expected = f"Il learner menziona correttamente {entity.canonical_name}"
        if entity.definition:
            expected += f" e i concetti chiave: {entity.definition[:80]}"

        return {
            "question": question,
            "expected_answer": expected,
            "wrong_answer_patterns": [
                {
                    "pattern": f"confonde {entity.canonical_name} con altro",
                    "misconception": "terminology_confusion",
                }
            ],
        }

    def _generate_content_points_llm(
        self,
        blueprint: ModuleBlueprint,
        config: CourseConfig,
        entity_names: list[str],
        entity_definitions: dict[str, str],
    ) -> dict[str, str]:
        """Generate content points via a single LLM call.

        Returns a dict mapping keys to content text:
        - "hook": hook content
        - "teach_{entity_name}": teach content per entity
        - "example_{entity_name}": example content per entity
        """
        entity_info = []
        for name in entity_names[:6]:
            defn = entity_definitions.get(name, "N/A")
            entity_info.append(f"- {name}: {defn[:120]}")

        chunk_context = []
        for eid in blueprint.entity_ids[:4]:
            for chunk in self.ckb.get_chunks_for_entity(eid)[:1]:
                chunk_context.append(chunk.content[:150])

        system_prompt = prompt_manager.get("skeleton", "content_points_system")

        entity_keys = []
        for name in entity_names[:6]:
            entity_keys.append(f'"teach_{name}": "spiegazione chiara di {name} con fatti dal CKB"')
            entity_keys.append(
                f'"example_{name}": "esempio pratico di {name} adatto al contesto del pubblico"'
            )

        json_keys = (
            '{"hook": "contenuto coinvolgente per aprire il modulo",\n'
            + ",\n".join(entity_keys)
            + "}"
        )

        user_prompt = prompt_manager.render(
            "skeleton",
            "content_points_user",
            title=blueprint.title,
            audience_role=config.audience.role,
            audience_seniority=config.audience.seniority.value,
            entity_info="\n".join(entity_info),
            chunk_context="\n".join(chunk_context),
            json_keys=json_keys,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="skeleton_content_points",
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=2000)
        if isinstance(result, dict):
            return {k: str(v) for k, v in result.items() if v}
        return {}

    def _predict_misconceptions(
        self,
        blueprint: ModuleBlueprint,
        config: CourseConfig,
        entity_names: list[str],
        entity_definitions: dict[str, str],
    ) -> list[Misconception]:
        """Predict common misconceptions for this module."""
        if self.llm and entity_names:
            try:
                return self._predict_misconceptions_llm(
                    blueprint, config, entity_names, entity_definitions
                )
            except Exception:
                logger.warning("LLM misconceptions failed, using template")

        return self._predict_misconceptions_template(blueprint, entity_names)

    def _predict_misconceptions_llm(
        self,
        blueprint: ModuleBlueprint,
        config: CourseConfig,
        entity_names: list[str],
        entity_definitions: dict[str, str],
    ) -> list[Misconception]:
        """Predict misconceptions using LLM for audience-specific predictions."""
        entity_info = "\n".join(
            f"- {name}: {entity_definitions.get(name, 'N/A')[:100]}" for name in entity_names[:6]
        )

        categories_str = ", ".join(c.value for c in MisconceptionCategory)

        system_prompt = prompt_manager.get("skeleton", "misconceptions_system")
        user_prompt = prompt_manager.render(
            "skeleton",
            "misconceptions_user",
            audience_role=config.audience.role,
            audience_seniority=config.audience.seniority.value,
            entity_info=entity_info,
            categories=categories_str,
        )
        user_prompt = append_regeneration_prompt_brief(
            user_prompt,
            config,
            prompt_target="skeleton_misconceptions",
        )

        result = self.llm.generate_json(system_prompt, user_prompt, max_tokens=1000)
        items = result.get("items", result) if isinstance(result, dict) else result
        if not isinstance(items, list):
            items = [items] if isinstance(items, dict) else []

        misconceptions: list[Misconception] = []
        for item in items[:5]:
            if not isinstance(item, dict):
                continue
            cat_str = item.get("category", "terminology_confusion")
            try:
                category = MisconceptionCategory(cat_str)
            except ValueError:
                category = MisconceptionCategory.TERMINOLOGY_CONFUSION

            eidx = item.get("entity_index", 0)
            related_ids = []
            if 0 <= eidx < len(blueprint.entity_ids):
                related_ids = [blueprint.entity_ids[eidx]]
            elif blueprint.entity_ids:
                related_ids = [blueprint.entity_ids[0]]

            trigger_phrases = item.get("trigger_phrases", [])
            if isinstance(trigger_phrases, str):
                trigger_phrases = [trigger_phrases]

            misconceptions.append(
                Misconception(
                    category=category,
                    description=str(item.get("description", "")),
                    trigger_phrases=[str(t) for t in trigger_phrases[:5]],
                    related_entity_ids=related_ids,
                    correction_approach=str(item.get("correction_approach", "")),
                )
            )

        if not misconceptions:
            return self._predict_misconceptions_template(blueprint, entity_names)

        return misconceptions

    def _predict_misconceptions_template(
        self,
        blueprint: ModuleBlueprint,
        entity_names: list[str],
    ) -> list[Misconception]:
        """Predict misconceptions using diversified category rotation."""
        misconceptions: list[Misconception] = []
        cat_idx = 0

        if len(entity_names) >= 2:
            for i in range(len(entity_names)):
                for j in range(i + 1, len(entity_names)):
                    category = self.MISCONCEPTION_CATEGORIES[
                        cat_idx % len(self.MISCONCEPTION_CATEGORIES)
                    ]
                    cat_idx += 1

                    misconceptions.append(
                        Misconception(
                            category=category,
                            description=prompt_manager.render(
                                "skeleton",
                                "misconception_confusion",
                                entity_a=entity_names[i],
                                entity_b=entity_names[j],
                            ),
                            trigger_phrases=[
                                prompt_manager.render(
                                    "skeleton",
                                    "misconception_trigger_same",
                                    entity_a=entity_names[i],
                                    entity_b=entity_names[j],
                                ),
                                prompt_manager.get("skeleton", "misconception_trigger_generic"),
                            ],
                            related_entity_ids=[
                                blueprint.entity_ids[i],
                                blueprint.entity_ids[j],
                            ]
                            if i < len(blueprint.entity_ids) and j < len(blueprint.entity_ids)
                            else [],
                            correction_approach=prompt_manager.render(
                                "skeleton",
                                "misconception_correction",
                                entity_a=entity_names[i],
                                entity_b=entity_names[j],
                            ),
                        )
                    )
                    if len(misconceptions) >= 3:
                        break
                if len(misconceptions) >= 3:
                    break

        return misconceptions

    def _generate_fallbacks(
        self,
        blueprint: ModuleBlueprint,
        entity_names: list[str],
    ) -> list[FallbackExplanation]:
        """Generate fallback explanations with diversified approaches."""
        fallbacks: list[FallbackExplanation] = []

        for i, eid in enumerate(blueprint.entity_ids[:4]):
            entity = self.ckb.get_entity(eid)
            if not entity:
                continue

            chunks = self.ckb.get_chunks_for_entity(eid)
            approach = self.FALLBACK_APPROACHES[i % len(self.FALLBACK_APPROACHES)]

            hint_map = {
                FallbackApproach.ANALOGY: prompt_manager.render(
                    "skeleton",
                    "fallback_analogy",
                    entity_name=entity.canonical_name,
                ),
                FallbackApproach.SIMPLIFICATION: prompt_manager.render(
                    "skeleton",
                    "fallback_simplification",
                    entity_name=entity.canonical_name,
                ),
                FallbackApproach.EXAMPLE: prompt_manager.render(
                    "skeleton",
                    "fallback_example",
                    entity_name=entity.canonical_name,
                ),
                FallbackApproach.CONTRAST: prompt_manager.render(
                    "skeleton",
                    "fallback_contrast",
                    entity_name=entity.canonical_name,
                ),
            }

            fallbacks.append(
                FallbackExplanation(
                    for_entity_ids=[eid],
                    approach=approach,
                    content_hint=hint_map[approach],
                    reference_chunk_ids=[c.id for c in chunks[:2]],
                )
            )

        return fallbacks
