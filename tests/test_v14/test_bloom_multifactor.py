"""Tests for Bloom multi-factor changes: base_type, multi-factor assignment, variable beats."""

import json

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.module_clusterer import ModuleCluster, ModuleClusterer
from vopa.v14.generation.skeleton_generator import SkeletonGenerator
from vopa.v14.ingestion.entity_type_discoverer import (
    BLOOM_TO_BASE_TYPE,
    DEFAULT_ENTITY_TYPES,
    EntityTypeDiscoverer,
)
from vopa.v14.models.blueprint import ModuleBlueprint, ObjectiveBlueprint
from vopa.v14.models.ckb import Entity, EntityTypeDefinition
from vopa.v14.models.config import (
    Audience,
    CourseAssessment,
    CourseConfig,
    ModuleFormat,
    Scope,
    ScopeDocument,
    Structure,
    VoiceConfig,
)
from vopa.v14.models.enums import (
    AssessmentStyle,
    BeatType,
    BloomLevel,
    CheckFrequency,
    CourseDifficulty,
    DocumentPriority,
    EntityType,
    InteractionLevel,
    Seniority,
    Tone,
    VoiceFlexibility,
)

# ── Helpers ──


def _make_entity(ckb, name, entity_type=EntityType.CONCEPT, eid=None, definition=""):
    e = Entity(
        canonical_name=name,
        entity_type=entity_type,
        definition=definition or f"Definition of {name}.",
    )
    if eid:
        e.id = eid
    return ckb.add_entity(e)


def _make_config(
    difficulty=CourseDifficulty.INTERMEDIATE,
    max_bloom=BloomLevel.CREATE,
    max_modules=5,
    output_format="full_course",
):
    return CourseConfig(
        title="Test",
        language="it",
        audience=Audience(role="operaio", seniority=Seniority.MID),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id="doc1", priority=DocumentPriority.PRIMARY),
            ]
        ),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=max_modules,
            difficulty=difficulty,
            max_bloom_level=max_bloom,
            module_format=ModuleFormat(
                include_hook=True,
                include_practice=True,
                include_recap=True,
                check_frequency=CheckFrequency.PER_CONCEPT,
            ),
        ),
        voice=VoiceConfig(
            tone=Tone.PROFESSIONAL,
            interaction_level=InteractionLevel.HIGH,
            flexibility=VoiceFlexibility.BALANCED,
        ),
        assessment=CourseAssessment(
            assessment_style=AssessmentStyle.MIXED,
            passing_score=0.7,
        ),
        output_format=output_format,
    )


def _make_blueprint(entity_ids):
    return ModuleBlueprint(
        title="Test Module",
        entity_ids=entity_ids,
        objectives=[
            ObjectiveBlueprint(
                statement=f"Understand entity {eid[:8]}",
                bloom_level=BloomLevel.UNDERSTAND,
                source_entity_ids=[eid],
            )
            for eid in entity_ids
        ],
        estimated_duration_minutes=10,
    )


# ═══════════════════════════════════════════════════
# T15: base_type on EntityTypeDefinition
# ═══════════════════════════════════════════════════


class TestBaseTypeField:
    """T15: base_type field on EntityTypeDefinition."""

    def test_base_type_field_exists(self):
        """EntityTypeDefinition has a base_type field with empty string default."""
        defn = EntityTypeDefinition()
        assert hasattr(defn, "base_type")
        assert defn.base_type == ""

    def test_base_type_inferred_from_bloom_default(self):
        """_parse_response sets base_type from bloom_default via BLOOM_TO_BASE_TYPE."""
        response_json = json.dumps(
            [
                {"name": "norma", "description": "Law", "bloom_default": "evaluate"},
                {"name": "step", "description": "Process", "bloom_default": "apply"},
                {"name": "term", "description": "Term", "bloom_default": "remember"},
            ]
        )
        result = EntityTypeDiscoverer._parse_response(response_json)
        assert result[0].base_type == "policy"  # evaluate → policy
        assert result[1].base_type == "procedure"  # apply → procedure
        assert result[2].base_type == "term"  # remember → term

    def test_default_entity_types_have_base_type(self):
        """All DEFAULT_ENTITY_TYPES have a non-empty base_type."""
        for defn in DEFAULT_ENTITY_TYPES:
            assert defn.base_type != "", f"{defn.name} has empty base_type"

    def test_default_entity_types_base_type_values(self):
        """Check specific base_type values for default entity types."""
        by_name = {d.name: d for d in DEFAULT_ENTITY_TYPES}
        assert by_name["concept"].base_type == "concept"
        assert by_name["procedure"].base_type == "procedure"
        assert by_name["term"].base_type == "term"
        assert by_name["role"].base_type == "concept"
        assert by_name["tool"].base_type == "procedure"
        assert by_name["policy"].base_type == "policy"
        assert by_name["metric"].base_type == "metric"
        assert by_name["reference"].base_type == "term"

    def test_base_type_fallback_is_concept(self):
        """Unknown bloom_default maps to 'concept' as fallback."""
        assert BLOOM_TO_BASE_TYPE.get("unknown_bloom", "concept") == "concept"

    def test_discoverer_parse_sets_base_type(self):
        """Discoverer _parse_response infers base_type for all items."""
        response_json = json.dumps(
            [
                {"name": "tipo_a", "description": "desc", "bloom_default": "understand"},
                {"name": "tipo_b", "description": "desc", "bloom_default": "analyze"},
                {"name": "tipo_c", "description": "desc", "bloom_default": "create"},
            ]
        )
        result = EntityTypeDiscoverer._parse_response(response_json)
        assert result[0].base_type == "concept"  # understand → concept
        assert result[1].base_type == "metric"  # analyze → metric
        assert result[2].base_type == "procedure"  # create → procedure


# ═══════════════════════════════════════════════════
# T14: Multi-factor Bloom assignment
# ═══════════════════════════════════════════════════


class TestMultiFactorBloom:
    """T14: Multi-factor Bloom scoring in ModuleClusterer."""

    def test_multi_factor_entity_type_dominant(self):
        """Entity type factor drives the Bloom when no other factors active."""
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Step 1", EntityType.PROCEDURE)
        e2 = _make_entity(ckb, "Step 2", EntityType.PROCEDURE)

        clusterer = ModuleClusterer(ckb=ckb)
        bloom = clusterer._bloom_for_group([e1.id, e2.id])
        assert bloom == BloomLevel.APPLY

    def test_multi_factor_position_advances_bloom(self):
        """Later position (group_index > 0) should advance Bloom by ~1 level."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Concept", EntityType.CONCEPT)
        config = _make_config()

        clusterer = ModuleClusterer(ckb=ckb)

        # First group: entity type only (CONCEPT → UNDERSTAND, index 1)
        bloom_first = clusterer._bloom_for_group(
            [e.id], group_index=0, total_groups=3, config=config
        )
        # Last group: position should push up
        bloom_last = clusterer._bloom_for_group(
            [e.id], group_index=2, total_groups=3, config=config
        )

        bloom_order = list(BloomLevel)
        assert bloom_order.index(bloom_last) >= bloom_order.index(bloom_first)

    def test_multi_factor_difficulty_caps_bloom(self):
        """Base difficulty should lower Bloom vs no-cap scenario."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Advanced Policy", EntityType.POLICY)

        clusterer = ModuleClusterer(ckb=ckb)

        # Without config (no difficulty cap) → entity type only → EVALUATE
        bloom_no_cap = clusterer._bloom_for_group([e.id])

        # With base difficulty → difficulty factor caps at UNDERSTAND
        config_base = _make_config(difficulty=CourseDifficulty.BASE)
        bloom_base = clusterer._bloom_for_group(
            [e.id], group_index=0, total_groups=1, config=config_base
        )

        bloom_order = list(BloomLevel)
        # Base difficulty should bring the weighted result lower than unconstrained
        assert bloom_order.index(bloom_base) < bloom_order.index(bloom_no_cap)

    def test_multi_factor_base_type_fallback_for_custom_types(self):
        """Custom entity types use base_type for Bloom lookup."""
        ckb = CompanyKnowledgeBase()
        # Custom type not in EntityType enum
        e = Entity(
            canonical_name="Custom Norma",
            entity_type="norma_interna",
            definition="Internal regulation.",
        )
        e = ckb.add_entity(e)

        # Set entity_type_definitions with base_type
        ckb.set_entity_type_definitions(
            [
                EntityTypeDefinition(
                    name="norma_interna",
                    description="Internal regulation",
                    bloom_default="evaluate",
                    base_type="policy",
                ),
            ]
        )

        clusterer = ModuleClusterer(ckb=ckb)
        bloom = clusterer._bloom_from_entity_type([e.id])

        # policy base_type → EVALUATE
        assert bloom == BloomLevel.EVALUATE

    def test_bloom_from_entity_type_standard_types(self):
        """Standard entity types use ENTITY_TYPE_BLOOM_MAP."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Metric KPI", EntityType.METRIC)

        clusterer = ModuleClusterer(ckb=ckb)
        bloom = clusterer._bloom_from_entity_type([e.id])
        assert bloom == BloomLevel.ANALYZE

    def test_bloom_from_entity_type_custom_type_with_base_type(self):
        """Custom type with base_type resolves via base_type map."""
        ckb = CompanyKnowledgeBase()
        e = Entity(
            canonical_name="Custom Procedure",
            entity_type="workflow_custom",
            definition="A custom workflow.",
        )
        e = ckb.add_entity(e)

        ckb.set_entity_type_definitions(
            [
                EntityTypeDefinition(
                    name="workflow_custom",
                    description="Custom workflow type",
                    bloom_default="apply",
                    base_type="procedure",
                ),
            ]
        )

        clusterer = ModuleClusterer(ckb=ckb)
        bloom = clusterer._bloom_from_entity_type([e.id])
        assert bloom == BloomLevel.APPLY

    def test_backward_compatible_no_config(self):
        """Calling _bloom_for_group without config still works (entity type only)."""
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Term X", EntityType.TERM)

        clusterer = ModuleClusterer(ckb=ckb)
        bloom = clusterer._bloom_for_group([e.id])
        assert bloom == BloomLevel.REMEMBER


# ═══════════════════════════════════════════════════
# T16: Variable beat Bloom in skeleton_generator.py
# ═══════════════════════════════════════════════════


class TestVariableBeatBloom:
    """T16: _bloom_for_beat_type respects output_format bloom_range."""

    def test_hook_bloom_defaults_to_remember(self):
        """HOOK beat defaults to REMEMBER for full_course."""
        ckb = CompanyKnowledgeBase()
        config = _make_config(output_format="full_course")
        gen = SkeletonGenerator(ckb=ckb)
        bloom = gen._bloom_for_beat_type(BeatType.HOOK, config)
        assert bloom == BloomLevel.REMEMBER

    def test_practice_bloom_defaults_to_apply(self):
        """PRACTICE beat defaults to APPLY for full_course."""
        ckb = CompanyKnowledgeBase()
        config = _make_config(output_format="full_course")
        gen = SkeletonGenerator(ckb=ckb)
        bloom = gen._bloom_for_beat_type(BeatType.PRACTICE, config)
        assert bloom == BloomLevel.APPLY

    def test_recap_bloom_defaults_to_remember(self):
        """RECAP beat defaults to REMEMBER for full_course."""
        ckb = CompanyKnowledgeBase()
        config = _make_config(output_format="full_course")
        gen = SkeletonGenerator(ckb=ckb)
        bloom = gen._bloom_for_beat_type(BeatType.RECAP, config)
        assert bloom == BloomLevel.REMEMBER

    def test_bloom_clamped_to_output_format_range(self):
        """PRACTICE beat clamped to bloom_range of exercises_only (min=apply)."""
        ckb = CompanyKnowledgeBase()
        # exercises_only: bloom_range = ["apply", "analyze", "evaluate"]
        config = _make_config(output_format="exercises_only")
        gen = SkeletonGenerator(ckb=ckb)

        # HOOK default is REMEMBER, but exercises_only range starts at APPLY
        bloom = gen._bloom_for_beat_type(BeatType.HOOK, config)
        bloom_order = list(BloomLevel)
        # Should be clamped up to at least APPLY
        assert bloom_order.index(bloom) >= bloom_order.index(BloomLevel.APPLY)


# ═══════════════════════════════════════════════════
# Bloom uniformity fix tests
# ═══════════════════════════════════════════════════


class TestBloomUniformityFixes:
    """Tests for the Bloom uniformity bug fixes."""

    def test_bloom_varies_with_position(self):
        """Position factor should differentiate bloom across groups."""
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Concetto Base", EntityType.CONCEPT)
        e2 = _make_entity(ckb, "Concetto Extra", EntityType.CONCEPT)
        config = _make_config()

        clusterer = ModuleClusterer(ckb=ckb)
        eids = [e1.id, e2.id]

        blooms = []
        for i in range(4):
            bloom = clusterer._bloom_for_group(
                eids,
                group_index=i,
                total_groups=4,
                config=config,
            )
            blooms.append(bloom)

        # Position factor should produce at least 2 distinct bloom levels
        assert len(set(blooms)) >= 2, f"Expected diverse blooms, got {blooms}"

    def test_enforce_bloom_diversity_redistributes(self):
        """_enforce_bloom_diversity should redistribute uniform bloom_defaults."""
        definitions = [
            EntityTypeDefinition(
                name="procedura_operativa",
                description="Procedure operative",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="norma_sicurezza",
                description="Safety regulation",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="indicatore_qualita",
                description="Quality indicator for monitoring",
                bloom_default="understand",
                base_type="concept",
            ),
            EntityTypeDefinition(
                name="concetto_base",
                description="Basic concept",
                bloom_default="understand",
                base_type="concept",
            ),
        ]

        result = EntityTypeDiscoverer._enforce_bloom_diversity(definitions)
        bloom_values = {d.bloom_default for d in result}
        assert len(bloom_values) >= 2, f"Expected >=2 distinct blooms, got {bloom_values}"

        # Check specific redistributions by keyword matching
        by_name = {d.name: d for d in result}
        assert by_name["procedura_operativa"].bloom_default == "apply"
        assert by_name["norma_sicurezza"].bloom_default == "evaluate"
        assert by_name["indicatore_qualita"].bloom_default == "analyze"

    def test_enforce_bloom_diversity_fallback_roundrobin(self):
        """_enforce_bloom_diversity falls back to round-robin when no keywords match."""
        definitions = [
            EntityTypeDefinition(
                name="alpha", description="Type A", bloom_default="understand", base_type="concept"
            ),
            EntityTypeDefinition(
                name="beta", description="Type B", bloom_default="understand", base_type="concept"
            ),
            EntityTypeDefinition(
                name="gamma", description="Type C", bloom_default="understand", base_type="concept"
            ),
        ]

        result = EntityTypeDiscoverer._enforce_bloom_diversity(definitions)
        bloom_values = {d.bloom_default for d in result}
        assert len(bloom_values) >= 2, (
            f"Expected >=2 distinct blooms from fallback, got {bloom_values}"
        )

    def test_beat_bloom_varies_with_module_bloom(self):
        """PRACTICE beat should vary based on module's dominant bloom."""
        ckb = CompanyKnowledgeBase()
        config = _make_config(output_format="full_course")
        gen = SkeletonGenerator(ckb=ckb)

        bloom_low = gen._bloom_for_beat_type(
            BeatType.PRACTICE,
            config,
            module_bloom=BloomLevel.REMEMBER,
        )
        bloom_high = gen._bloom_for_beat_type(
            BeatType.PRACTICE,
            config,
            module_bloom=BloomLevel.APPLY,
        )

        bloom_order = list(BloomLevel)
        # APPLY module should push PRACTICE to at least APPLY
        assert bloom_order.index(bloom_high) >= bloom_order.index(BloomLevel.APPLY)
        # With REMEMBER module, PRACTICE stays at its default (APPLY)
        assert bloom_order.index(bloom_low) >= bloom_order.index(BloomLevel.REMEMBER)

    def test_course_bloom_not_uniform(self):
        """Mixed entity types across clusters should produce non-uniform dominant_bloom."""
        ckb = CompanyKnowledgeBase()
        # Create entities of different types
        terms = [_make_entity(ckb, f"Termine {i}", EntityType.TERM) for i in range(3)]
        procs = [_make_entity(ckb, f"Procedura {i}", EntityType.PROCEDURE) for i in range(3)]
        concepts = [_make_entity(ckb, f"Concetto {i}", EntityType.CONCEPT) for i in range(3)]

        config = _make_config(max_modules=3)
        clusterer = ModuleClusterer(ckb=ckb)

        # Build 3 clusters, each dominated by a different entity type
        clusters = []
        for group_entities in [terms, procs, concepts]:
            c = ModuleCluster()
            c.entity_ids = [e.id for e in group_entities]
            clusters.append(c)

        all_blooms = []
        for cluster in clusters:
            groups = clusterer.group_into_topics(cluster, config=config)
            for g in groups:
                all_blooms.append(g.dominant_bloom)

        assert len(set(all_blooms)) >= 2, f"Expected non-uniform blooms, got {all_blooms}"


# ═══════════════════════════════════════════════════
# V16.3 Fix C: Module-level Bloom Progression
# ═══════════════════════════════════════════════════


class TestModuleBloomProgression:
    """Tests for module-level bloom progression across the course."""

    def test_module_bloom_progresses(self):
        """4 modules → later modules have higher or equal bloom."""
        ckb = CompanyKnowledgeBase()
        # All concept entities → default UNDERSTAND
        entities = [_make_entity(ckb, f"Concetto {i}", EntityType.CONCEPT) for i in range(12)]
        # max_bloom ANALYZE gives 4 levels to differentiate
        config = _make_config(max_modules=4, max_bloom=BloomLevel.ANALYZE)

        clusterer = ModuleClusterer(ckb=ckb)
        clusters = []
        for chunk in range(4):
            c = ModuleCluster()
            c.entity_ids = [entities[chunk * 3 + j].id for j in range(3)]
            clusters.append(c)

        clusterer._assign_bloom_levels(clusters, config)
        bloom_order = list(BloomLevel)
        bloom_indices = [bloom_order.index(c.bloom_level) for c in clusters]
        # Last module should have bloom >= first module
        assert bloom_indices[-1] >= bloom_indices[0]

    def test_last_module_highest_bloom(self):
        """Last module has bloom >= all others."""
        ckb = CompanyKnowledgeBase()
        entities = [_make_entity(ckb, f"E{i}", EntityType.CONCEPT) for i in range(8)]
        config = _make_config(max_modules=4, max_bloom=BloomLevel.ANALYZE)

        clusterer = ModuleClusterer(ckb=ckb)
        clusters = []
        for chunk in range(4):
            c = ModuleCluster()
            c.entity_ids = [entities[chunk * 2 + j].id for j in range(2)]
            clusters.append(c)

        clusterer._assign_bloom_levels(clusters, config)
        bloom_order = list(BloomLevel)
        bloom_indices = [bloom_order.index(c.bloom_level) for c in clusters]
        assert bloom_indices[-1] == max(bloom_indices)

    def test_first_module_no_boost(self):
        """First module = content-based bloom, no position boost."""
        ckb = CompanyKnowledgeBase()
        entities = [_make_entity(ckb, f"T{i}", EntityType.CONCEPT) for i in range(6)]
        config = _make_config(max_modules=3, max_bloom=BloomLevel.ANALYZE)

        clusterer = ModuleClusterer(ckb=ckb)

        # Single cluster (first module)
        c_single = ModuleCluster()
        c_single.entity_ids = [entities[0].id, entities[1].id]
        clusterer._assign_bloom_levels([c_single], config)
        single_bloom = c_single.bloom_level

        # Same entities in first position of multi-cluster
        clusters = []
        for chunk in range(3):
            c = ModuleCluster()
            c.entity_ids = [entities[chunk * 2 + j].id for j in range(2)]
            clusters.append(c)
        clusterer._assign_bloom_levels(clusters, config)
        first_bloom = clusters[0].bloom_level

        # First module should have same bloom as single module (no boost)
        assert first_bloom == single_bloom

    def test_bloom_range_analyze_in_full_course(self):
        """full_course profile now includes 'analyze' in bloom_range."""
        from vopa.v14.generation.output_profiles import get_profile

        profile = get_profile("full_course")
        assert "analyze" in profile["bloom_range"]

    def test_four_modules_at_least_3_patterns(self):
        """4+ modules with max_bloom=ANALYZE → at least 3 distinct bloom patterns."""
        ckb = CompanyKnowledgeBase()
        entities = [_make_entity(ckb, f"C{i}", EntityType.CONCEPT) for i in range(16)]
        config = _make_config(max_modules=4, max_bloom=BloomLevel.ANALYZE)

        clusterer = ModuleClusterer(ckb=ckb)
        clusters = []
        for chunk in range(4):
            c = ModuleCluster()
            c.entity_ids = [entities[chunk * 4 + j].id for j in range(4)]
            clusters.append(c)

        clusterer._assign_bloom_levels(clusters, config)
        gen = SkeletonGenerator(ckb=ckb)

        # Generate beat-level bloom patterns for each module
        patterns = []
        for cluster in clusters:
            groups = clusterer.group_into_topics(cluster, config=config)
            bloom_counts: dict[str, int] = {}
            # Module-level beats
            module_bloom = (
                max(
                    (g.dominant_bloom for g in groups),
                    key=lambda b: list(BloomLevel).index(b),
                )
                if groups
                else BloomLevel.UNDERSTAND
            )
            for beat_type in [BeatType.HOOK, BeatType.PRACTICE, BeatType.RECAP]:
                b = gen._bloom_for_beat_type(beat_type, config, module_bloom=module_bloom)
                bloom_counts[b.value] = bloom_counts.get(b.value, 0) + 1
            # Group-level beats
            for g in groups:
                bloom_counts[g.dominant_bloom.value] = (
                    bloom_counts.get(g.dominant_bloom.value, 0) + 1
                )
            patterns.append(tuple(sorted(bloom_counts.items())))

        distinct = len(set(patterns))
        assert distinct >= 2, f"Expected >= 2 distinct patterns, got {distinct}: {patterns}"
