"""Tests for V16.7 generation quality fixes (Q1-Q5)."""

from unittest.mock import MagicMock

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.blueprint_generator import BlueprintGenerator
from vopa.v14.generation.module_clusterer import ModuleCluster, TopicGroup
from vopa.v14.generation.skeleton_generator import SkeletonGenerator
from vopa.v14.models.blueprint import ModuleBlueprint, ObjectiveBlueprint
from vopa.v14.models.ckb import Entity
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
from vopa.v14.models.runtime import (
    Beat,
    ConversationSkeleton,
    CourseModule,
    RetrievalContext,
)

# ── Helpers ──


def _make_entity(ckb, name, entity_type=EntityType.CONCEPT, definition=""):
    e = Entity(
        canonical_name=name,
        entity_type=entity_type,
        definition=definition or f"Definition of {name} for testing purposes that is long enough.",
    )
    return ckb.add_entity(e).id


def _make_config(**overrides):
    defaults = dict(
        title="Test",
        language="it",
        audience=Audience(role="operaio", seniority=Seniority.MID),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id="doc1", priority=DocumentPriority.PRIMARY),
            ],
        ),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=5,
            difficulty=CourseDifficulty.INTERMEDIATE,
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
    )
    defaults.update(overrides)
    return CourseConfig(**defaults)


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


def _make_course_module(beats, title="Mod"):
    """Create a minimal CourseModule with given beats."""
    return CourseModule(
        sequence_order=1,
        title=title,
        estimated_duration_minutes=10,
        retrieval_context=RetrievalContext(
            primary_entity_ids=[],
            context_entity_ids=[],
            primary_chunk_ids=[],
            supporting_chunk_ids=[],
        ),
        objectives=[],
        skeleton=ConversationSkeleton(beats=beats),
    )


def _beat(beat_type, bloom=BloomLevel.UNDERSTAND, seq=0, topic="T"):
    return Beat(
        sequence=seq,
        type=beat_type,
        topic=topic,
        bloom_level=bloom,
        estimated_duration_seconds=60,
        entity_ids=[],
        chunk_ids=[],
    )


# ═══════════════════════════════════════════════════
# Q1 — Content-type beat routing per topic group
# ═══════════════════════════════════════════════════


class TestQ1ContentTypeBeatRouting:
    """Q1: per-group content type routes EXAMPLE/CHECK correctly."""

    def test_content_type_for_group_method(self):
        """Unit test: _content_type_for_group returns correct content type."""
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Procedura A", EntityType.PROCEDURE)
        e2 = _make_entity(ckb, "Procedura B", EntityType.PROCEDURE)
        gen = SkeletonGenerator(ckb=ckb)

        result = gen._content_type_for_group([e1, e2])
        assert result == "procedure"

    def test_per_group_beats_applied(self):
        """Term group skips EXAMPLE, concept group gets it."""
        ckb = CompanyKnowledgeBase()
        # Term entities (CONTENT_TYPE_BEATS["term"] = ["teach", "check"])
        t1 = _make_entity(ckb, "Termine Uno", EntityType.TERM)
        t2 = _make_entity(ckb, "Termine Due", EntityType.TERM)
        # Concept entities (CONTENT_TYPE_BEATS["concept"] = ["teach", "example", "check"])
        c1 = _make_entity(ckb, "Concetto Alpha", EntityType.CONCEPT)

        config = _make_config()
        gen = SkeletonGenerator(ckb=ckb)

        # Group 1: terms only
        term_group = TopicGroup(
            entity_ids=[t1, t2],
            topic_label="Termini",
            dominant_bloom=BloomLevel.REMEMBER,
        )
        # Group 2: concept
        concept_group = TopicGroup(
            entity_ids=[c1],
            topic_label="Concetti",
            dominant_bloom=BloomLevel.UNDERSTAND,
        )

        bp = _make_blueprint([t1, t2, c1])
        module = gen.generate_module(
            bp,
            config,
            0,
            1,
            topic_groups=[term_group, concept_group],
        )

        beats = module.skeleton.beats
        beat_types = [(b.type, b.topic) for b in beats]

        # Term group should NOT have EXAMPLE
        term_beats = [bt for bt, topic in beat_types if topic == "Termini"]
        assert BeatType.EXAMPLE not in term_beats

        # Concept group SHOULD have EXAMPLE (if content is long enough)
        concept_beats = [bt for bt, topic in beat_types if topic == "Concetti"]
        assert BeatType.EXAMPLE in concept_beats

    def test_profile_superset_overrides(self):
        """exercises_only profile blocks EXAMPLE regardless of content type."""
        ckb = CompanyKnowledgeBase()
        c1 = _make_entity(ckb, "Concetto Test", EntityType.CONCEPT)

        config = _make_config(output_format="exercises_only")
        gen = SkeletonGenerator(ckb=ckb)

        group = TopicGroup(
            entity_ids=[c1],
            topic_label="Concetti",
            dominant_bloom=BloomLevel.UNDERSTAND,
        )

        bp = _make_blueprint([c1])
        module = gen.generate_module(bp, config, 0, 1, topic_groups=[group])
        beat_types = [b.type for b in module.skeleton.beats]

        # exercises_only beat_sequence is ["check", "practice"] — no example
        assert BeatType.EXAMPLE not in beat_types


# ═══════════════════════════════════════════════════
# Q2 — Subgroup example distribution
# ═══════════════════════════════════════════════════


class TestQ2SubgroupExampleDistribution:
    """Q2: example beats distributed across sub-groups, not first-only."""

    def test_subgroup_no_first_only_example_bias(self):
        """2 sub-groups: both get EXAMPLE (not just first)."""
        ckb = CompanyKnowledgeBase()
        # Need > MAX_ENTITIES_PER_TEACH (3) to get 2 sub-groups
        entities = []
        for i in range(6):
            eid = _make_entity(
                ckb,
                f"Concetto Sub {i}",
                EntityType.CONCEPT,
                definition=f"A sufficiently long definition for concept {i} that exceeds 20 chars.",
            )
            entities.append(eid)

        config = _make_config()
        gen = SkeletonGenerator(ckb=ckb)

        group = TopicGroup(
            entity_ids=entities,
            topic_label="Big Group",
            dominant_bloom=BloomLevel.UNDERSTAND,
        )

        bp = _make_blueprint(entities)
        module = gen.generate_module(bp, config, 0, 1, topic_groups=[group])

        example_beats = [b for b in module.skeleton.beats if b.type == BeatType.EXAMPLE]
        # 6 entities → 2 sub-groups of 3 each → both should get EXAMPLE
        assert len(example_beats) >= 2

    def test_three_subgroups_cap_examples(self):
        """3 sub-groups: max 2 EXAMPLE beats (capped by MAX_EXAMPLES_PER_GROUP)."""
        ckb = CompanyKnowledgeBase()
        entities = []
        for i in range(9):
            eid = _make_entity(
                ckb,
                f"Concetto Cap {i}",
                EntityType.CONCEPT,
                definition=f"A sufficiently long definition for concept {i} that exceeds 20 chars.",
            )
            entities.append(eid)

        config = _make_config()
        gen = SkeletonGenerator(ckb=ckb)

        group = TopicGroup(
            entity_ids=entities,
            topic_label="Very Big Group",
            dominant_bloom=BloomLevel.UNDERSTAND,
        )

        bp = _make_blueprint(entities)
        module = gen.generate_module(bp, config, 0, 1, topic_groups=[group])

        example_beats = [b for b in module.skeleton.beats if b.type == BeatType.EXAMPLE]
        # 9 entities → 3 sub-groups → max 2 examples
        assert len(example_beats) <= SkeletonGenerator.MAX_EXAMPLES_PER_GROUP


# ═══════════════════════════════════════════════════
# Q3 — Objective cap + dedupe
# ═══════════════════════════════════════════════════


class TestQ3ObjectiveCapDedupe:
    """Q3: objectives capped at 3-5, deduped, entity-spread enforced."""

    def test_objective_count_capped(self):
        """8 entities → max 5 objectives."""
        ckb = CompanyKnowledgeBase()
        entity_ids = []
        for i in range(8):
            eid = _make_entity(ckb, f"Entita {i}", EntityType.CONCEPT)
            entity_ids.append(eid)

        cluster = ModuleCluster()
        cluster.entity_ids = entity_ids
        cluster.bloom_level = BloomLevel.UNDERSTAND
        gen = BlueprintGenerator(ckb=ckb)
        config = _make_config()

        objectives = gen._generate_objectives(cluster, [f"Entita {i}" for i in range(8)], config)
        assert len(objectives) <= BlueprintGenerator.MAX_OBJECTIVES_PER_MODULE

    def test_objective_deduplication(self):
        """Identical statements are removed."""
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Concetto X", EntityType.CONCEPT)

        gen = BlueprintGenerator(ckb=ckb)
        objectives = [
            ObjectiveBlueprint(
                statement="Spiegare il concetto X",
                bloom_level=BloomLevel.UNDERSTAND,
                source_entity_ids=[e1],
            ),
            ObjectiveBlueprint(
                statement="Spiegare il concetto X",  # duplicate
                bloom_level=BloomLevel.UNDERSTAND,
                source_entity_ids=[e1],
            ),
            ObjectiveBlueprint(
                statement="Applicare il concetto X",
                bloom_level=BloomLevel.APPLY,
                source_entity_ids=[e1],
            ),
            ObjectiveBlueprint(
                statement="Analizzare il concetto Y",
                bloom_level=BloomLevel.ANALYZE,
                source_entity_ids=[e1],
            ),
        ]
        result = gen._cap_and_dedupe_objectives(objectives, [e1])
        statements = [o.statement for o in result]
        # "Spiegare il concetto X" should appear only once
        assert statements.count("Spiegare il concetto X") == 1

    def test_entity_concentration_capped(self):
        """Max 2 objectives per entity — excess goes to overflow."""
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Entita A", EntityType.CONCEPT)
        e2 = _make_entity(ckb, "Entita B", EntityType.CONCEPT)

        gen = BlueprintGenerator(ckb=ckb)
        objectives = [
            ObjectiveBlueprint(
                statement=f"Obiettivo {i} per A",
                bloom_level=BloomLevel.UNDERSTAND,
                source_entity_ids=[e1],
            )
            for i in range(4)
        ] + [
            ObjectiveBlueprint(
                statement=f"Obiettivo {i} per B",
                bloom_level=BloomLevel.APPLY,
                source_entity_ids=[e2],
            )
            for i in range(2)
        ]
        result = gen._cap_and_dedupe_objectives(objectives, [e1, e2])

        # Count per entity
        from collections import Counter

        counts = Counter(o.source_entity_ids[0] for o in result if o.source_entity_ids)
        assert (
            counts[e1] <= BlueprintGenerator.MAX_OBJECTIVES_PER_ENTITY + 1
        )  # +1 overflow pad allowed
        assert len(result) <= BlueprintGenerator.MAX_OBJECTIVES_PER_MODULE

    def test_small_module_under_min(self):
        """2 entities → returned as-is (under MIN threshold)."""
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "A", EntityType.CONCEPT)
        e2 = _make_entity(ckb, "B", EntityType.CONCEPT)

        gen = BlueprintGenerator(ckb=ckb)
        objectives = [
            ObjectiveBlueprint(
                statement="Obiettivo A",
                bloom_level=BloomLevel.UNDERSTAND,
                source_entity_ids=[e1],
            ),
            ObjectiveBlueprint(
                statement="Obiettivo B",
                bloom_level=BloomLevel.UNDERSTAND,
                source_entity_ids=[e2],
            ),
        ]
        result = gen._cap_and_dedupe_objectives(objectives, [e1, e2])
        assert len(result) == 2  # returned as-is


# ═══════════════════════════════════════════════════
# Q4 — Module pattern diversity
# ═══════════════════════════════════════════════════


class TestQ4ModulePatternDiversity:
    """Q4: diversify_module_patterns ensures ≥3 distinct patterns."""

    def _identical_module(self, idx=0):
        """Create a module with an identical beat pattern."""
        beats = [
            _beat(BeatType.HOOK, BloomLevel.REMEMBER, 0),
            _beat(BeatType.TEACH, BloomLevel.UNDERSTAND, 1),
            _beat(BeatType.EXAMPLE, BloomLevel.UNDERSTAND, 2),
            _beat(BeatType.CHECK, BloomLevel.UNDERSTAND, 3),
            _beat(BeatType.PRACTICE, BloomLevel.APPLY, 4),
            _beat(BeatType.RECAP, BloomLevel.REMEMBER, 5),
        ]
        return _make_course_module(beats, title=f"Mod {idx}")

    def test_pattern_diversity_policy_multi_module(self):
        """5 identical modules → ≥3 distinct patterns after diversification."""
        modules = [self._identical_module(i) for i in range(5)]
        profile_beats = {"hook", "teach", "example", "check", "practice", "recap"}

        SkeletonGenerator.diversify_module_patterns(
            modules, min_distinct=3, profile_beats=profile_beats
        )

        def pattern_key(mod):
            return tuple((b.type.value, b.bloom_level.value) for b in mod.skeleton.beats)

        distinct = len(set(pattern_key(m) for m in modules))
        assert distinct >= 3

    def test_diversity_noop_under_4_modules(self):
        """3 modules → no mutation (below threshold)."""
        modules = [self._identical_module(i) for i in range(3)]
        # Capture original patterns
        original_patterns = [
            tuple((b.type.value, b.bloom_level.value) for b in m.skeleton.beats) for m in modules
        ]

        SkeletonGenerator.diversify_module_patterns(modules)

        after_patterns = [
            tuple((b.type.value, b.bloom_level.value) for b in m.skeleton.beats) for m in modules
        ]
        assert original_patterns == after_patterns

    def test_diversity_noop_already_diverse(self):
        """Already diverse → no mutation."""
        m1 = _make_course_module(
            [
                _beat(BeatType.HOOK, BloomLevel.REMEMBER, 0),
                _beat(BeatType.TEACH, BloomLevel.UNDERSTAND, 1),
            ],
            title="M1",
        )
        m2 = _make_course_module(
            [
                _beat(BeatType.TEACH, BloomLevel.APPLY, 0),
                _beat(BeatType.CHECK, BloomLevel.APPLY, 1),
            ],
            title="M2",
        )
        m3 = _make_course_module(
            [
                _beat(BeatType.TEACH, BloomLevel.UNDERSTAND, 0),
                _beat(BeatType.EXAMPLE, BloomLevel.UNDERSTAND, 1),
                _beat(BeatType.CHECK, BloomLevel.UNDERSTAND, 2),
            ],
            title="M3",
        )
        m4 = _make_course_module(
            [
                _beat(BeatType.HOOK, BloomLevel.UNDERSTAND, 0),
                _beat(BeatType.TEACH, BloomLevel.APPLY, 1),
                _beat(BeatType.PRACTICE, BloomLevel.APPLY, 2),
            ],
            title="M4",
        )

        modules = [m1, m2, m3, m4]
        original_beat_count = sum(len(m.skeleton.beats) for m in modules)

        SkeletonGenerator.diversify_module_patterns(modules)

        after_beat_count = sum(len(m.skeleton.beats) for m in modules)
        # No beats should have been added or removed
        assert original_beat_count == after_beat_count

    def test_diversity_preserves_example_beat(self):
        """After mutation, each module still has ≥1 EXAMPLE if profile includes 'example'."""
        modules = [self._identical_module(i) for i in range(5)]
        profile_beats = {"hook", "teach", "example", "check", "practice", "recap"}

        SkeletonGenerator.diversify_module_patterns(
            modules, min_distinct=3, profile_beats=profile_beats
        )

        for mod in modules:
            has_example = any(b.type == BeatType.EXAMPLE for b in mod.skeleton.beats)
            assert has_example, f"Module '{mod.title}' lost all EXAMPLE beats"


# ═══════════════════════════════════════════════════
# Q5 — Prompt hardening
# ═══════════════════════════════════════════════════


class TestQ5PromptHardening:
    """Q5: practice scenario truncation."""

    def test_practice_scenario_truncated(self):
        """LLM returns long values → scenario ≤300, task ≤150."""
        ckb = CompanyKnowledgeBase()
        _make_entity(ckb, "Concetto Lungo", EntityType.CONCEPT)

        mock_llm = MagicMock()
        mock_llm.generate_json.return_value = {
            "scenario": "A" * 600,
            "task": "B" * 400,
            "success_criteria": "C" * 400,
        }

        gen = SkeletonGenerator(ckb=ckb, llm=mock_llm)
        result = gen._generate_practice_scenario_llm(
            entity_names=["Concetto Lungo"],
            entity_definitions={"Concetto Lungo": "def"},
            teach_content_points=["punto 1"],
            bloom_level=BloomLevel.APPLY,
            config=_make_config(),
        )

        assert len(result["scenario"]) <= 300
        assert len(result["task"]) <= 150
        assert len(result["success_criteria"]) <= 150
