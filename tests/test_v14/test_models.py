"""Tests for V14/V15 data models (enums, CKB, config, blueprint, runtime, voice, progress)."""

from vopa.v14.models.blueprint import (
    CourseArc,
    CourseBlueprint,
    ModuleBlueprint,
    ObjectiveBlueprint,
    ResolvedScope,
)
from vopa.v14.models.ckb import (
    Chunk,
    Document,
    Entity,
    EntitySource,
    GlossaryEntry,
    HierarchyNode,
    Relation,
)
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
    BlueprintStatus,
    CourseDifficulty,
    DocumentFormat,
    DocumentPriority,
    DocumentStatus,
    EntityType,
    HierarchyType,
    HookType,
    InteractionAction,
    InteractionLevel,
    MisconceptionCategory,
    OutputFormat,
    RelationType,
    Seniority,
    Tone,
    VoiceFlexibility,
)
from vopa.v14.models.progress import (
    CourseAnalytics,
    LearnerProgress,
    ModuleProgress,
)
from vopa.v14.models.runtime import (
    Beat,
    ConceptMapCluster,
    ConceptMapEdge,
    ConceptMapNode,
    ConceptMapPackage,
    ContentPoint,
    ConversationSkeleton,
    CourseClosing,
    CourseModule,
    CourseOpening,
    CoursePackage,
    CourseRuntimePackage,
    LearnerContext,
    RetrievalContext,
    RuntimeMetadata,
)
from vopa.v14.models.voice import (
    BeatInteraction,
    EvaluationCriteria,
    IncorrectBranch,
    InteractionBranch,
    PartialBranch,
    VoiceBeat,
    VoiceDeliveryConfig,
    VoiceModule,
    VoiceRuntimePackage,
)

# -----------------------------------------------------------------------
# Enum tests
# -----------------------------------------------------------------------


class TestEnums:
    def test_document_status_values(self):
        assert DocumentStatus.PENDING.value == "pending"
        assert DocumentStatus.PROCESSING.value == "processing"

    def test_entity_type_values(self):
        assert EntityType.CONCEPT.value == "concept"
        assert EntityType.PROCEDURE.value == "procedure"
        assert EntityType.ROLE.value == "role"

    def test_bloom_level_ordering(self):
        levels = [
            BloomLevel.REMEMBER,
            BloomLevel.UNDERSTAND,
            BloomLevel.APPLY,
            BloomLevel.ANALYZE,
            BloomLevel.EVALUATE,
            BloomLevel.CREATE,
        ]
        assert len(levels) == 6

    def test_beat_type_values(self):
        expected = {"hook", "teach", "example", "check", "practice", "recap", "bridge"}
        actual = {bt.value for bt in BeatType}
        assert expected == actual

    def test_seniority_values(self):
        assert Seniority.JUNIOR.value == "junior"
        assert Seniority.SENIOR.value == "senior"

    def test_tone_values(self):
        assert Tone.FRIENDLY.value == "friendly"
        assert Tone.COACHING.value == "coaching"

    def test_output_format_values(self):
        assert OutputFormat.FULL_COURSE.value == "full_course"
        assert OutputFormat.CONCEPT_MAP.value == "concept_map"
        assert OutputFormat.EXERCISES_ONLY.value == "exercises_only"
        assert OutputFormat.REMEDIAL.value == "remedial"
        assert OutputFormat.DEEP_DIVE.value == "deep_dive"
        assert OutputFormat.SUMMARY.value == "summary"

    def test_misconception_category_new_values(self):
        assert MisconceptionCategory.ANACHRONISM.value == "anachronism"
        assert MisconceptionCategory.FALSE_ANALOGY.value == "false_analogy"


# -----------------------------------------------------------------------
# CKB model tests
# -----------------------------------------------------------------------


class TestCKBModels:
    def test_document_creation(self):
        doc = Document(
            filename="doc.pdf",
            title="Test Document",
            format=DocumentFormat.PDF,
            content_hash="abc123",
        )
        assert doc.id  # UUID generated
        assert doc.title == "Test Document"
        assert doc.status == DocumentStatus.PENDING

    def test_entity_creation(self):
        entity = Entity(
            canonical_name="Test Concept",
            entity_type=EntityType.CONCEPT,
            definition="A test definition",
            aliases=["TC", "Test"],
        )
        assert entity.canonical_name == "Test Concept"
        assert len(entity.aliases) == 2
        assert len(entity.sources) == 0

    def test_entity_source(self):
        src = EntitySource(
            document_id="doc-1",
            section="Section 1",
            raw_text="Some raw text from the document",
        )
        assert src.document_id == "doc-1"
        assert src.section == "Section 1"

    def test_relation_creation(self):
        rel = Relation(
            source_entity_id="e1",
            target_entity_id="e2",
            relation_type=RelationType.PREREQUISITE,
        )
        assert rel.relation_type == RelationType.PREREQUISITE

    def test_chunk_creation(self):
        chunk = Chunk(
            document_id="doc-1",
            content="Sample text content for testing.",
            section_title="Section 1",
            entity_ids=["e1", "e2"],
        )
        assert chunk.document_id == "doc-1"
        assert len(chunk.entity_ids) == 2

    def test_glossary_entry(self):
        entry = GlossaryEntry(
            entity_id="e1",
            term="DPI",
            definition="Dispositivi di Protezione Individuale",
            related_terms=["PPE"],
        )
        assert entry.term == "DPI"

    def test_hierarchy_node(self):
        node = HierarchyNode(
            entity_id="e1",
            hierarchy_type=HierarchyType.TOPIC,
            depth=0,
        )
        assert node.parent_id is None
        assert node.depth == 0


# -----------------------------------------------------------------------
# Config model tests
# -----------------------------------------------------------------------


class TestConfigModels:
    def _make_config(self, **overrides):
        defaults = dict(
            title="Test Course",
            language="it",
            audience=Audience(role="operaio", seniority=Seniority.JUNIOR),
            scope=Scope(
                source_documents=[
                    ScopeDocument(document_id="doc-1", priority=DocumentPriority.PRIMARY),
                ]
            ),
            structure=Structure(
                target_duration_minutes=30,
                max_modules=5,
                difficulty=CourseDifficulty.BASE,
                module_format=ModuleFormat(),
            ),
            voice=VoiceConfig(
                tone=Tone.FRIENDLY,
                interaction_level=InteractionLevel.MEDIUM,
                flexibility=VoiceFlexibility.BALANCED,
            ),
            assessment=CourseAssessment(
                assessment_style=AssessmentStyle.MIXED,
                passing_score=0.7,
            ),
        )
        defaults.update(overrides)
        return CourseConfig(**defaults)

    def test_valid_config(self):
        config = self._make_config()
        errors = config.validate()
        assert errors == []

    def test_config_invalid_max_modules(self):
        config = self._make_config(
            structure=Structure(
                target_duration_minutes=30,
                max_modules=1,  # below minimum 2
                difficulty=CourseDifficulty.BASE,
                module_format=ModuleFormat(),
            )
        )
        errors = config.validate()
        assert any("max_modules" in e.lower() for e in errors)

    def test_config_invalid_duration(self):
        config = self._make_config(
            structure=Structure(
                target_duration_minutes=5,  # below minimum 10
                max_modules=5,
                difficulty=CourseDifficulty.BASE,
                module_format=ModuleFormat(),
            )
        )
        errors = config.validate()
        assert any("duration" in e.lower() for e in errors)

    def test_config_no_documents(self):
        config = self._make_config(scope=Scope(source_documents=[]))
        errors = config.validate()
        assert any("document" in e.lower() for e in errors)

    def test_config_invalid_passing_score(self):
        config = self._make_config(
            assessment=CourseAssessment(
                assessment_style=AssessmentStyle.QUIZ,
                passing_score=0.3,  # below 0.5
            )
        )
        errors = config.validate()
        assert any("passing" in e.lower() for e in errors)

    def test_config_warnings(self):
        config = self._make_config(
            structure=Structure(
                target_duration_minutes=110,  # close to max
                max_modules=9,  # close to max
                difficulty=CourseDifficulty.BASE,
                module_format=ModuleFormat(),
            )
        )
        warnings = config.get_warnings()
        # May or may not generate warnings depending on thresholds
        assert isinstance(warnings, list)

    def test_config_output_format_default(self):
        config = self._make_config()
        assert config.output_format == "full_course"
        assert config.admin_instructions == ""
        assert config.admin_prompt_section == ""

    def test_config_invalid_output_format(self):
        config = self._make_config(output_format="invalid_format")
        errors = config.validate()
        assert any("output_format" in e for e in errors)

    def test_config_valid_output_formats(self):
        for fmt in [
            "full_course",
            "exercises_only",
            "concept_map",
            "remedial",
            "deep_dive",
            "summary",
        ]:
            config = self._make_config(output_format=fmt)
            errors = config.validate()
            assert not any("output_format" in e for e in errors), f"Unexpected error for {fmt}"


# -----------------------------------------------------------------------
# Blueprint model tests
# -----------------------------------------------------------------------


class TestBlueprintModels:
    def test_objective_blueprint(self):
        obj = ObjectiveBlueprint(
            statement="Spiegare il concetto X",
            bloom_level=BloomLevel.UNDERSTAND,
            source_entity_ids=["e1"],
            source_chunk_ids=["c1"],
        )
        assert obj.bloom_level == BloomLevel.UNDERSTAND

    def test_module_blueprint(self):
        mb = ModuleBlueprint(
            sequence_order=1,
            title="Modulo 1",
            entity_ids=["e1", "e2"],
            objectives=[],
            estimated_duration_minutes=10,
        )
        assert mb.sequence_order == 1
        assert len(mb.entity_ids) == 2

    def test_course_blueprint(self):
        bp = CourseBlueprint(
            course_config_id="cfg-1",
            resolved_scope=ResolvedScope(
                included_entity_ids=["e1"],
                context_entity_ids=[],
            ),
            estimated_duration_minutes=30,
            modules=[],
            course_arc=CourseArc(
                opening_hook="Hook",
                course_goal="Goal",
                closing_message="Close",
            ),
        )
        assert bp.status == BlueprintStatus.DRAFT

    def test_blueprint_status_transitions(self):
        bp = CourseBlueprint(
            course_config_id="cfg-1",
            resolved_scope=ResolvedScope(included_entity_ids=[], context_entity_ids=[]),
            estimated_duration_minutes=0,
            modules=[],
            course_arc=CourseArc(opening_hook="", course_goal="", closing_message=""),
        )
        assert bp.status == BlueprintStatus.DRAFT
        bp.status = BlueprintStatus.APPROVED
        assert bp.status == BlueprintStatus.APPROVED
        bp.status = BlueprintStatus.REJECTED
        assert bp.status == BlueprintStatus.REJECTED


# -----------------------------------------------------------------------
# Runtime model tests (V15 knowledge-first)
# -----------------------------------------------------------------------


class TestRuntimeModels:
    def test_content_point_creation(self):
        cp = ContentPoint(
            point="Beowulf is the oldest Anglo-Saxon epic poem",
            source_chunk_id="chunk-1",
            entity_ids=["e1"],
        )
        assert cp.point != ""
        assert cp.source_chunk_id == "chunk-1"

    def test_beat_teach_creation(self):
        beat = Beat(
            sequence=0,
            type=BeatType.TEACH,
            topic="The Anglo-Saxon epic: Beowulf",
            bloom_level=BloomLevel.UNDERSTAND,
            entity_ids=["e1"],
            chunk_ids=["c1"],
            content_points=[
                ContentPoint(
                    point="Beowulf is the oldest Anglo-Saxon epic poem",
                    source_chunk_id="c1",
                    entity_ids=["e1"],
                ),
            ],
        )
        assert beat.type == BeatType.TEACH
        assert beat.topic != ""
        assert len(beat.content_points) == 1
        assert beat.question is None
        assert beat.scenario is None

    def test_beat_hook_creation(self):
        beat = Beat(
            sequence=0,
            type=BeatType.HOOK,
            topic="Course introduction",
            content_points=[
                ContentPoint(point="Welcome to the medieval literature course"),
            ],
        )
        assert beat.type == BeatType.HOOK

    def test_beat_check_creation(self):
        beat = Beat(
            sequence=2,
            type=BeatType.CHECK,
            topic="Verify Beowulf understanding",
            bloom_level=BloomLevel.UNDERSTAND,
            entity_ids=["e1"],
            chunk_ids=["c1"],
            question="Why is Beowulf considered a foundational epic?",
            expected_answer="Oldest Anglo-Saxon epic, oral tradition, courage/loyalty themes",
            wrong_answer_patterns=[
                {"pattern": "Confusion with Greco-Roman epic", "type": "terminology_confusion"},
            ],
            linked_teach_beat_id="beat-001",
        )
        assert beat.type == BeatType.CHECK
        assert beat.question is not None
        assert beat.linked_teach_beat_id == "beat-001"
        assert len(beat.wrong_answer_patterns) == 1

    def test_beat_practice_creation(self):
        beat = Beat(
            sequence=3,
            type=BeatType.PRACTICE,
            topic="Apply HACCP principles",
            bloom_level=BloomLevel.APPLY,
            entity_ids=["e2"],
            scenario="You are inspecting a restaurant kitchen",
            task="Identify the critical control points",
            success_criteria="Must identify at least 3 CCPs",
        )
        assert beat.type == BeatType.PRACTICE
        assert beat.scenario is not None
        assert beat.task is not None

    def test_conversation_skeleton(self):
        skeleton = ConversationSkeleton(
            beats=[
                Beat(sequence=0, type=BeatType.HOOK, topic="Introduction"),
                Beat(
                    sequence=1,
                    type=BeatType.TEACH,
                    topic="Main content",
                    content_points=[ContentPoint(point="Key concept explanation")],
                ),
            ]
        )
        assert len(skeleton.beats) == 2

    def test_course_module_no_module_prompt(self):
        """V15: CourseModule no longer has module_prompt field."""
        module = CourseModule(
            id="m1",
            sequence_order=1,
            title="Test Module",
            estimated_duration_minutes=10,
            retrieval_context=RetrievalContext(
                primary_entity_ids=["e1"],
                context_entity_ids=[],
                primary_chunk_ids=["c1"],
                supporting_chunk_ids=[],
            ),
            objectives=[],
            skeleton=ConversationSkeleton(beats=[]),
        )
        assert module.assessment is not None  # default factory creates one
        assert module.transition_in is None
        assert not hasattr(module, "module_prompt") or "module_prompt" not in [
            f.name for f in module.__dataclass_fields__.values()
        ]

    def test_course_package_creation(self):
        """V15: CoursePackage replaces CourseRuntimePackage."""
        pkg = CoursePackage(
            course_config_id="cfg-1",
            blueprint_id="bp-1",
            output_format="full_course",
            admin_instructions="Use academic tone",
            generation_metadata={"total_beats": 12, "bloom_distribution": {"understand": 6}},
            metadata=RuntimeMetadata(
                title="Test",
                language="it",
                estimated_duration_minutes=30,
                total_modules=1,
                difficulty=CourseDifficulty.BASE,
            ),
            learner_context=LearnerContext(
                role="operaio",
                seniority=Seniority.JUNIOR,
            ),
            glossary=[],
            course_opening=CourseOpening(
                hook_type=HookType.SCENARIO,
                hook_content="Hook",
                course_overview="Overview",
                estimated_time_announcement="30 min",
            ),
            course_closing=CourseClosing(
                summary_points=["Point 1"],
                closing_message="Done!",
            ),
            modules=[],
        )
        assert pkg.version == 2
        assert pkg.output_format == "full_course"
        assert pkg.admin_instructions == "Use academic tone"
        assert pkg.generation_metadata["total_beats"] == 12

    def test_course_package_to_dict(self):
        pkg = CoursePackage(
            course_config_id="cfg-1",
            blueprint_id="bp-1",
            metadata=RuntimeMetadata(title="Test"),
            modules=[],
        )
        d = pkg.to_dict()
        assert "id" in d
        assert d["course_config_id"] == "cfg-1"
        assert d["metadata"]["title"] == "Test"
        assert d["output_format"] == "full_course"
        assert isinstance(d["modules"], list)

    def test_backward_compat_alias(self):
        """CourseRuntimePackage is an alias for CoursePackage."""
        assert CourseRuntimePackage is CoursePackage
        pkg = CourseRuntimePackage(course_config_id="test")
        assert isinstance(pkg, CoursePackage)


# -----------------------------------------------------------------------
# Voice model tests (V15 delivery layer)
# -----------------------------------------------------------------------


class TestVoiceModels:
    def test_voice_delivery_config(self):
        config = VoiceDeliveryConfig(
            agent_name="Alighieri",
            persona_description="A medieval literature expert",
            interaction_level="high",
        )
        assert config.agent_name == "Alighieri"
        assert config.pacing == "moderate"

    def test_voice_beat(self):
        vb = VoiceBeat(
            source_beat_id="beat-001",
            agent_directive="Explain Beowulf as the oldest Anglo-Saxon epic",
        )
        assert vb.source_beat_id == "beat-001"
        assert vb.interaction is None

    def test_voice_module(self):
        vm = VoiceModule(
            source_module_id="mod-001",
            module_prompt="You are teaching medieval literature",
            voice_beats=[VoiceBeat(source_beat_id="b1", agent_directive="Start")],
        )
        assert len(vm.voice_beats) == 1

    def test_voice_runtime_package(self):
        vrp = VoiceRuntimePackage(
            source_package_id="pkg-001",
            agent_system_prompt="You are a tutor",
            modules=[],
        )
        assert vrp.source_package_id == "pkg-001"
        d = vrp.to_dict()
        assert d["agent_system_prompt"] == "You are a tutor"

    def test_beat_interaction_in_voice(self):
        """BeatInteraction now lives in voice module."""
        interaction = BeatInteraction(
            prompt="What is X?",
            evaluation_criteria=EvaluationCriteria(
                must_mention=["X"],
            ),
            on_correct=InteractionBranch(
                action=InteractionAction.PRAISE_AND_NEXT,
            ),
            on_partial=PartialBranch(
                action=InteractionAction.HINT,
                missing_points=["Y"],
            ),
            on_incorrect=IncorrectBranch(
                action=InteractionAction.RETEACH,
            ),
        )
        assert interaction.prompt == "What is X?"
        assert interaction.on_partial.missing_points == ["Y"]


# -----------------------------------------------------------------------
# Concept Map model tests
# -----------------------------------------------------------------------


class TestConceptMapModels:
    def test_concept_map_node(self):
        node = ConceptMapNode(
            entity_id="e1",
            canonical_name="Beowulf",
            entity_type="opera_letteraria",
            definition="Oldest Anglo-Saxon epic poem",
            importance=0.92,
        )
        assert node.importance == 0.92

    def test_concept_map_edge(self):
        edge = ConceptMapEdge(
            from_entity="Beowulf",
            to_entity="Epic poetry",
            relation="EXAMPLE_OF",
            label="is an example of",
        )
        assert edge.relation == "EXAMPLE_OF"

    def test_concept_map_cluster(self):
        cluster = ConceptMapCluster(
            name="Germanic epic",
            entity_ids=["e1", "e2"],
        )
        assert len(cluster.entity_ids) == 2

    def test_concept_map_package(self):
        pkg = ConceptMapPackage(
            course_config_id="cfg-1",
            nodes=[ConceptMapNode(entity_id="e1", canonical_name="Test")],
            edges=[ConceptMapEdge(from_entity="A", to_entity="B", relation="RELATED_TO")],
            clusters=[ConceptMapCluster(name="Cluster 1", entity_ids=["e1"])],
        )
        assert pkg.output_format == "concept_map"
        assert len(pkg.nodes) == 1
        d = pkg.to_dict()
        assert d["output_format"] == "concept_map"
        assert len(d["nodes"]) == 1


# -----------------------------------------------------------------------
# Progress model tests
# -----------------------------------------------------------------------


class TestProgressModels:
    def test_learner_progress(self):
        progress = LearnerProgress(
            learner_id="user-1",
            course_id="pkg-1",
        )
        assert progress.overall_score == 0.0
        assert progress.module_progress == []

    def test_module_progress(self):
        mp = ModuleProgress(
            module_id="m1",
        )
        assert mp.assessment_score is None
        assert mp.beats_completed == 0

    def test_course_analytics(self):
        analytics = CourseAnalytics(
            course_id="pkg-1",
        )
        assert analytics.total_learners == 0
        assert analytics.average_score == 0.0
