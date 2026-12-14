"""V14/V15 Runtime Package Models - Knowledge-first course output.

This module defines the ``CoursePackage`` and all nested dataclasses that
constitute the knowledge-layer output of the build-time course generator.
The ``CoursePackage`` contains pure structured knowledge (what to teach,
in what order, with what depth) and is renderer-agnostic.

Delivery-specific models (voice agent directives, interactions) live in
``vopa.v14.models.voice``.
"""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4

from vopa.v14.models.ckb import GlossaryEntry
from vopa.v14.models.enums import (
    AssessmentStyle,
    BeatType,
    BloomLevel,
    CourseDifficulty,
    FallbackApproach,
    HookType,
    MisconceptionCategory,
    Seniority,
    VerificationMethod,
)

# === Course Opening & Closing ===


@dataclass
class CourseOpening:
    """Opening section delivered before the first module.

    Attributes:
        hook_type: Strategy for the opening hook (e.g. SCENARIO, QUESTION).
        hook_content: Text/hint for the hook.
        course_overview: Brief overview of the course goals and structure.
        estimated_time_announcement: Human-readable duration estimate
            (e.g. "circa 45 minuti").
    """

    hook_type: HookType = HookType.SCENARIO
    hook_content: str = ""
    course_overview: str = ""
    estimated_time_announcement: str = ""


@dataclass
class CourseClosing:
    """Closing section delivered after the last module.

    Attributes:
        summary_points: Bullet-point summary of all key takeaways.
        closing_message: Motivational/wrap-up message for the learner.
        next_steps: Optional suggested next actions or follow-up courses.
    """

    summary_points: list[str] = field(default_factory=list)
    closing_message: str = ""
    next_steps: str | None = None


# === Module Objective ===


@dataclass
class ModuleObjective:
    """A single learning objective within a module.

    Attributes:
        id: Unique identifier for this objective.
        statement: Human-readable objective statement.
        bloom_level: Cognitive level required (REMEMBER -> CREATE).
        entity_ids: CKB entity IDs this objective covers.
        verification_method: How understanding should be verified.
        verification_prompt: Prompt for verifying this objective.
        success_criteria: What constitutes successful demonstration.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    statement: str = ""
    bloom_level: BloomLevel = BloomLevel.REMEMBER
    entity_ids: list[str] = field(default_factory=list)

    verification_method: VerificationMethod = VerificationMethod.QUESTION
    verification_prompt: str = ""
    success_criteria: str = ""


# === Content Points & Beats (Knowledge Layer) ===


@dataclass
class ContentPoint:
    """A single content point within a TEACH beat.

    Attributes:
        point: The content statement (full sentence, >=3 words).
        source_chunk_id: CKB chunk ID grounding this point.
        entity_ids: CKB entity IDs this point relates to.
    """

    point: str = ""
    source_chunk_id: str = ""
    entity_ids: list[str] = field(default_factory=list)


@dataclass
class VisualAssetRef:
    """Reference to a source-backed visual asset attached to a beat.

    ``document_image_asset_id`` is the canonical identity used for lookup.
    ``image_id`` is denormalized metadata kept for trace/debug only.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    document_image_asset_id: str = ""
    image_id: str | None = None
    asset_type: str = "source_document"
    source_document_id: str | None = None
    page: int | None = None
    caption: str | None = None
    alt_text: str | None = None
    selection_mode: str = "auto"
    analysis_confidence: float | None = None
    source_heading: str | None = None


@dataclass
class Beat:
    """A single beat in the conversation skeleton - knowledge unit.

    Beats are the atomic units of the lesson flow. Each beat represents
    a knowledge unit, not a delivery instruction.

    Common fields (all beat types):
        id: Unique identifier.
        sequence: Execution order within the module (0-indexed).
        type: Beat category (HOOK, TEACH, EXAMPLE, CHECK, PRACTICE, RECAP, BRIDGE).
        topic: Topic label for this beat.
        bloom_level: Cognitive level for this beat.
        estimated_duration_seconds: Estimated time for this beat.
        entity_ids: CKB entity IDs this beat covers.
        chunk_ids: CKB chunk IDs for source grounding.

    TEACH/EXAMPLE/HOOK/RECAP/BRIDGE fields:
        content_points: Structured content points with source tracking.

    CHECK fields:
        question: The verification question.
        expected_answer: Expected answer description.
        wrong_answer_patterns: Predicted wrong answer patterns.
        linked_teach_beat_id: ID of the TEACH beat this checks.

    PRACTICE fields:
        scenario: Practice scenario description.
        task: What the learner should do.
        success_criteria: How to evaluate success.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    sequence: int = 0
    type: BeatType = BeatType.TEACH

    # Common fields
    topic: str = ""
    bloom_level: BloomLevel = BloomLevel.UNDERSTAND
    estimated_duration_seconds: int = 60
    entity_ids: list[str] = field(default_factory=list)
    chunk_ids: list[str] = field(default_factory=list)

    # TEACH/EXAMPLE/HOOK/RECAP/BRIDGE content
    content_points: list[ContentPoint] = field(default_factory=list)
    speaker_notes_md: str | None = None
    visual_assets: list[VisualAssetRef] = field(default_factory=list)
    visual_asset_state: str = "auto_eligible"

    # CHECK fields
    question: str | None = None
    expected_answer: str | None = None
    wrong_answer_patterns: list[dict] | None = None
    linked_teach_beat_id: str | None = None

    # PRACTICE fields
    scenario: str | None = None
    task: str | None = None
    success_criteria: str | None = None


@dataclass
class ConversationSkeleton:
    """Ordered sequence of beats forming the module's conversation flow.

    Attributes:
        beats: List of ``Beat`` objects in delivery order.
    """

    beats: list[Beat] = field(default_factory=list)


# === Assessment ===


@dataclass
class WrongAnswer:
    """A predicted wrong-answer pattern.

    Attributes:
        pattern: Description of the error pattern.
        misconception_type: Category of the underlying misconception.
        correction_hint: Suggested correction.
    """

    pattern: str = ""
    misconception_type: MisconceptionCategory = MisconceptionCategory.TERMINOLOGY_CONFUSION
    correction_hint: str = ""


@dataclass
class AssessmentQuestion:
    """A single assessment question for end-of-module evaluation.

    Attributes:
        id: Unique identifier.
        bloom_level: Cognitive level this question targets.
        objective_id: ID of the ModuleObjective this question assesses.
        question_text: The question text.
        evaluation: Dictionary with correct_answer_key_points,
            acceptable_variations, and common_wrong_answers.
        source_chunk_id: CKB chunk ID grounding the correct answer.
        source_citation: Human-readable citation for the source.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    bloom_level: BloomLevel = BloomLevel.REMEMBER
    objective_id: str = ""
    question_text: str = ""

    evaluation: dict = field(
        default_factory=lambda: {
            "correct_answer_key_points": [],
            "acceptable_variations": [],
            "common_wrong_answers": [],
        }
    )

    source_chunk_id: str = ""
    source_citation: str = ""
    speaker_notes_md: str | None = None


@dataclass
class ConversationalCriteria:
    """Criteria for open-ended conversational assessment.

    Attributes:
        indicators_of_understanding: Observable behaviours/statements
            indicating understanding.
        minimum_indicators_for_pass: How many indicators must be observed.
    """

    indicators_of_understanding: list[str] = field(default_factory=list)
    minimum_indicators_for_pass: int = 2


@dataclass
class ModuleAssessment:
    """Assessment configuration for a module.

    Attributes:
        type: Assessment style (QUIZ, CONVERSATIONAL, MIXED).
        passing_score: Score threshold for passing (0.0-1.0).
        questions: Discrete assessment questions.
        conversational_criteria: Observation-based criteria.
    """

    type: AssessmentStyle = AssessmentStyle.MIXED
    passing_score: float = 0.7
    questions: list[AssessmentQuestion] | None = None
    conversational_criteria: ConversationalCriteria | None = None


# === Misconception & Fallback ===


@dataclass
class Misconception:
    """An anticipated misconception to watch for.

    Attributes:
        id: Unique identifier.
        category: Type of misconception.
        description: Human-readable description.
        trigger_phrases: Learner phrases suggesting this misconception.
        related_entity_ids: CKB entities related to this misconception.
        correction_approach: How to correct this misconception.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    category: MisconceptionCategory = MisconceptionCategory.TERMINOLOGY_CONFUSION
    description: str = ""
    trigger_phrases: list[str] = field(default_factory=list)
    related_entity_ids: list[str] = field(default_factory=list)
    correction_approach: str = ""


@dataclass
class FallbackExplanation:
    """Alternative explanation when the learner doesn't understand.

    Attributes:
        id: Unique identifier.
        for_entity_ids: CKB entities this fallback explains.
        approach: Re-teaching strategy.
        content_hint: Hint/template for the fallback.
        reference_chunk_ids: CKB chunks to ground the fallback on.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    for_entity_ids: list[str] = field(default_factory=list)
    approach: FallbackApproach = FallbackApproach.ANALOGY
    content_hint: str = ""
    reference_chunk_ids: list[str] = field(default_factory=list)


# === Retrieval Context ===


@dataclass
class RetrievalContext:
    """CKB retrieval keys for a module.

    Attributes:
        primary_entity_ids: Main entities this module teaches.
        context_entity_ids: Related entities for background context.
        primary_chunk_ids: Source text chunks for grounding.
        supporting_chunk_ids: Additional chunks for deeper reference.
    """

    primary_entity_ids: list[str] = field(default_factory=list)
    context_entity_ids: list[str] = field(default_factory=list)
    primary_chunk_ids: list[str] = field(default_factory=list)
    supporting_chunk_ids: list[str] = field(default_factory=list)


# === Course Module ===


@dataclass
class CourseModule:
    """A single module in the course package.

    Each module is a self-contained lesson unit with its own objectives,
    conversation skeleton, assessment, and grounding context.
    No delivery-specific fields (module_prompt removed to voice layer).

    Attributes:
        id: Unique identifier.
        sequence_order: Delivery order within the course (0-indexed).
        title: Module title.
        estimated_duration_minutes: Expected duration for this module.
        retrieval_context: CKB retrieval keys for grounding.
        objectives: Learning objectives the module covers.
        skeleton: Ordered beat sequence defining the conversation flow.
        assessment: Assessment configuration.
        transition_in: Transition text when entering this module.
        transition_out: Transition text when leaving this module.
        anticipated_misconceptions: Misconceptions to watch for.
        fallbacks: Alternative explanations for re-teaching.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    sequence_order: int = 0
    title: str = ""
    estimated_duration_minutes: int = 0

    retrieval_context: RetrievalContext = field(default_factory=RetrievalContext)
    objectives: list[ModuleObjective] = field(default_factory=list)
    skeleton: ConversationSkeleton = field(default_factory=ConversationSkeleton)
    assessment: ModuleAssessment = field(default_factory=ModuleAssessment)

    intro_speaker_notes_md: str | None = None
    transition_in: str | None = None
    transition_out: str | None = None

    anticipated_misconceptions: list[Misconception] = field(default_factory=list)
    fallbacks: list[FallbackExplanation] = field(default_factory=list)


# === Top-Level Course Package ===


@dataclass
class RuntimeMetadata:
    """Course-level metadata.

    Attributes:
        title: Course title.
        language: ISO 639-1 language code (default "it").
        estimated_duration_minutes: Total course duration in minutes.
        total_modules: Number of modules in the course.
        difficulty: Course difficulty level.
    """

    title: str = ""
    language: str = "it"
    estimated_duration_minutes: int = 0
    total_modules: int = 0
    difficulty: CourseDifficulty = CourseDifficulty.BASE


@dataclass
class LearnerContext:
    """Pre-resolved learner context from the course configuration.

    Attributes:
        role: Learner's professional role.
        seniority: Experience level.
        assumed_knowledge: Topics the learner is expected to already know.
        learning_context: Why the learner is taking this course.
    """

    role: str = ""
    seniority: Seniority = Seniority.ENTRY
    assumed_knowledge: list[str] = field(default_factory=list)
    learning_context: str | None = None


@dataclass
class CoursePackage:
    """The complete course package - pure knowledge output.

    This is the top-level output of the build-time generation pipeline.
    Contains structured knowledge without delivery-specific fields.
    Serialize via ``to_dict()`` -> ``json.dumps()``.

    Attributes:
        id: Unique package identifier.
        course_config_id: ID of the CourseConfig that produced this.
        blueprint_id: ID of the CourseBlueprint this was built from.
        generated_at: UTC timestamp of generation.
        version: Schema version (2 for V15 knowledge-first).
        output_format: Output format used for generation.
        admin_instructions: Admin instructions used (for traceability).
        generation_metadata: Statistics about the generation run.
        metadata: Course-level metadata.
        learner_context: Pre-resolved learner profile.
        glossary: List of glossary entries for key terms.
        course_opening: Opening hook and overview.
        course_closing: Summary and closing.
        modules: Ordered list of course modules.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    course_config_id: str = ""
    blueprint_id: str = ""
    generated_at: datetime = field(default_factory=datetime.utcnow)
    version: int = 2

    output_format: str = "full_course"
    admin_instructions: str = ""
    generation_metadata: dict = field(default_factory=dict)

    metadata: RuntimeMetadata = field(default_factory=RuntimeMetadata)
    learner_context: LearnerContext = field(default_factory=LearnerContext)

    glossary: list[GlossaryEntry] = field(default_factory=list)

    course_opening: CourseOpening = field(default_factory=CourseOpening)
    course_closing: CourseClosing = field(default_factory=CourseClosing)

    modules: list[CourseModule] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Serialize to dictionary for JSON output."""
        import dataclasses

        def _serialize(obj):
            if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
                result = {}
                for f in dataclasses.fields(obj):
                    val = getattr(obj, f.name)
                    result[f.name] = _serialize(val)
                return result
            elif isinstance(obj, list):
                return [_serialize(item) for item in obj]
            elif isinstance(obj, dict):
                return {k: _serialize(v) for k, v in obj.items()}
            elif isinstance(obj, datetime):
                return obj.isoformat()
            elif hasattr(obj, "value"):  # Enum
                return obj.value
            return obj

        return _serialize(self)

    @classmethod
    def from_dict(cls, data: dict) -> "CoursePackage":
        """Deserialize a CoursePackage from dictionary data."""

        def _to_bloom(value) -> BloomLevel:
            try:
                return value if isinstance(value, BloomLevel) else BloomLevel(str(value))
            except Exception:
                return BloomLevel.REMEMBER

        def _to_beat_type(value) -> BeatType:
            try:
                return value if isinstance(value, BeatType) else BeatType(str(value))
            except Exception:
                return BeatType.TEACH

        def _to_hook_type(value) -> HookType:
            try:
                return value if isinstance(value, HookType) else HookType(str(value))
            except Exception:
                return HookType.SCENARIO

        def _to_assessment_style(value) -> AssessmentStyle:
            try:
                return value if isinstance(value, AssessmentStyle) else AssessmentStyle(str(value))
            except Exception:
                return AssessmentStyle.MIXED

        def _to_difficulty(value) -> CourseDifficulty:
            try:
                return (
                    value if isinstance(value, CourseDifficulty) else CourseDifficulty(str(value))
                )
            except Exception:
                return CourseDifficulty.BASE

        def _to_seniority(value) -> Seniority:
            try:
                return value if isinstance(value, Seniority) else Seniority(str(value))
            except Exception:
                return Seniority.ENTRY

        modules: list[CourseModule] = []
        for module_data in data.get("modules", []) or []:
            objectives = []
            for obj_data in module_data.get("objectives", []) or []:
                objectives.append(
                    ModuleObjective(
                        id=obj_data.get("id", str(uuid4())),
                        statement=obj_data.get("statement", ""),
                        bloom_level=_to_bloom(obj_data.get("bloom_level")),
                        entity_ids=list(obj_data.get("entity_ids", []) or []),
                        verification_method=(
                            VerificationMethod(obj_data["verification_method"])
                            if obj_data.get("verification_method")
                            else VerificationMethod.QUESTION
                        ),
                        verification_prompt=obj_data.get("verification_prompt", ""),
                        success_criteria=obj_data.get("success_criteria", ""),
                    )
                )

            beats = []
            for beat_data in module_data.get("skeleton", {}).get("beats", []) or []:
                beats.append(
                    Beat(
                        id=beat_data.get("id", str(uuid4())),
                        sequence=beat_data.get("sequence", 0),
                        type=_to_beat_type(beat_data.get("type")),
                        topic=beat_data.get("topic", ""),
                        bloom_level=_to_bloom(beat_data.get("bloom_level")),
                        estimated_duration_seconds=beat_data.get("estimated_duration_seconds", 60),
                        entity_ids=list(beat_data.get("entity_ids", []) or []),
                        chunk_ids=list(beat_data.get("chunk_ids", []) or []),
                        content_points=[
                            ContentPoint(
                                point=cp.get("point", ""),
                                source_chunk_id=cp.get("source_chunk_id", ""),
                                entity_ids=list(cp.get("entity_ids", []) or []),
                            )
                            for cp in beat_data.get("content_points", []) or []
                        ],
                        speaker_notes_md=beat_data.get("speaker_notes_md"),
                        visual_assets=[
                            VisualAssetRef(
                                id=item.get("id", str(uuid4())),
                                document_image_asset_id=item.get("document_image_asset_id", ""),
                                image_id=item.get("image_id"),
                                asset_type=item.get("asset_type", "source_document"),
                                source_document_id=item.get("source_document_id"),
                                page=item.get("page"),
                                caption=item.get("caption"),
                                alt_text=item.get("alt_text"),
                                selection_mode=item.get("selection_mode", "auto"),
                                analysis_confidence=item.get("analysis_confidence"),
                                source_heading=item.get("source_heading"),
                            )
                            for item in beat_data.get("visual_assets", []) or []
                            if item.get("document_image_asset_id")
                        ],
                        visual_asset_state=beat_data.get("visual_asset_state", "auto_eligible"),
                        question=beat_data.get("question"),
                        expected_answer=beat_data.get("expected_answer"),
                        wrong_answer_patterns=beat_data.get("wrong_answer_patterns"),
                        linked_teach_beat_id=beat_data.get("linked_teach_beat_id"),
                        scenario=beat_data.get("scenario"),
                        task=beat_data.get("task"),
                        success_criteria=beat_data.get("success_criteria"),
                    )
                )

            assessment_data = module_data.get("assessment", {}) or {}
            assessment_questions = []
            for q_data in assessment_data.get("questions", []) or []:
                assessment_questions.append(
                    AssessmentQuestion(
                        id=q_data.get("id", str(uuid4())),
                        bloom_level=_to_bloom(q_data.get("bloom_level")),
                        objective_id=q_data.get("objective_id", ""),
                        question_text=q_data.get("question_text", ""),
                        evaluation=dict(q_data.get("evaluation", {}) or {}),
                        source_chunk_id=q_data.get("source_chunk_id", ""),
                        source_citation=q_data.get("source_citation", ""),
                        speaker_notes_md=q_data.get("speaker_notes_md"),
                    )
                )

            conversational = assessment_data.get("conversational_criteria")
            conv_obj = None
            if isinstance(conversational, dict):
                conv_obj = ConversationalCriteria(
                    indicators_of_understanding=list(
                        conversational.get("indicators_of_understanding", []) or []
                    ),
                    minimum_indicators_for_pass=conversational.get(
                        "minimum_indicators_for_pass", 2
                    ),
                )

            modules.append(
                CourseModule(
                    id=module_data.get("id", str(uuid4())),
                    sequence_order=module_data.get("sequence_order", 0),
                    title=module_data.get("title", ""),
                    estimated_duration_minutes=module_data.get("estimated_duration_minutes", 0),
                    retrieval_context=RetrievalContext(
                        primary_entity_ids=list(
                            module_data.get("retrieval_context", {}).get("primary_entity_ids", [])
                            or []
                        ),
                        context_entity_ids=list(
                            module_data.get("retrieval_context", {}).get("context_entity_ids", [])
                            or []
                        ),
                        primary_chunk_ids=list(
                            module_data.get("retrieval_context", {}).get("primary_chunk_ids", [])
                            or []
                        ),
                        supporting_chunk_ids=list(
                            module_data.get("retrieval_context", {}).get("supporting_chunk_ids", [])
                            or []
                        ),
                    ),
                    objectives=objectives,
                    skeleton=ConversationSkeleton(beats=beats),
                    assessment=ModuleAssessment(
                        type=_to_assessment_style(assessment_data.get("type")),
                        passing_score=assessment_data.get("passing_score", 0.7),
                        questions=assessment_questions or None,
                        conversational_criteria=conv_obj,
                    ),
                    intro_speaker_notes_md=module_data.get("intro_speaker_notes_md"),
                    transition_in=module_data.get("transition_in"),
                    transition_out=module_data.get("transition_out"),
                    anticipated_misconceptions=[
                        Misconception(
                            id=item.get("id", str(uuid4())),
                            category=(
                                MisconceptionCategory(item["category"])
                                if item.get("category")
                                else MisconceptionCategory.TERMINOLOGY_CONFUSION
                            ),
                            description=item.get("description", ""),
                            trigger_phrases=list(item.get("trigger_phrases", []) or []),
                            related_entity_ids=list(item.get("related_entity_ids", []) or []),
                            correction_approach=item.get("correction_approach", ""),
                        )
                        for item in module_data.get("anticipated_misconceptions", []) or []
                    ],
                    fallbacks=[
                        FallbackExplanation(
                            id=item.get("id", str(uuid4())),
                            for_entity_ids=list(item.get("for_entity_ids", []) or []),
                            approach=(
                                FallbackApproach(item["approach"])
                                if item.get("approach")
                                else FallbackApproach.ANALOGY
                            ),
                            content_hint=item.get("content_hint", ""),
                            reference_chunk_ids=list(item.get("reference_chunk_ids", []) or []),
                        )
                        for item in module_data.get("fallbacks", []) or []
                    ],
                )
            )

        return cls(
            id=data.get("id", str(uuid4())),
            course_config_id=data.get("course_config_id", ""),
            blueprint_id=data.get("blueprint_id", ""),
            generated_at=(
                datetime.fromisoformat(data["generated_at"])
                if data.get("generated_at")
                else datetime.utcnow()
            ),
            version=data.get("version", 2),
            output_format=data.get("output_format", "full_course"),
            admin_instructions=data.get("admin_instructions", ""),
            generation_metadata=dict(data.get("generation_metadata", {}) or {}),
            metadata=RuntimeMetadata(
                title=data.get("metadata", {}).get("title", ""),
                language=data.get("metadata", {}).get("language", "it"),
                estimated_duration_minutes=data.get("metadata", {}).get(
                    "estimated_duration_minutes", 0
                ),
                total_modules=data.get("metadata", {}).get("total_modules", len(modules)),
                difficulty=_to_difficulty(data.get("metadata", {}).get("difficulty")),
            ),
            learner_context=LearnerContext(
                role=data.get("learner_context", {}).get("role", ""),
                seniority=_to_seniority(data.get("learner_context", {}).get("seniority")),
                assumed_knowledge=list(
                    data.get("learner_context", {}).get("assumed_knowledge", []) or []
                ),
                learning_context=data.get("learner_context", {}).get("learning_context"),
            ),
            glossary=[GlossaryEntry.from_dict(item) for item in data.get("glossary", []) or []],
            course_opening=CourseOpening(
                hook_type=_to_hook_type(data.get("course_opening", {}).get("hook_type")),
                hook_content=data.get("course_opening", {}).get("hook_content", ""),
                course_overview=data.get("course_opening", {}).get("course_overview", ""),
                estimated_time_announcement=data.get("course_opening", {}).get(
                    "estimated_time_announcement", ""
                ),
            ),
            course_closing=CourseClosing(
                summary_points=list(data.get("course_closing", {}).get("summary_points", []) or []),
                closing_message=data.get("course_closing", {}).get("closing_message", ""),
                next_steps=data.get("course_closing", {}).get("next_steps"),
            ),
            modules=modules,
        )


# Backward compatibility alias
CourseRuntimePackage = CoursePackage


# === Concept Map Output ===


@dataclass
class ConceptMapNode:
    """A node in a concept map.

    Attributes:
        entity_id: CKB entity ID.
        canonical_name: Entity display name.
        entity_type: Entity type string.
        definition: Entity definition text.
        importance: Importance score (0.0-1.0).
    """

    entity_id: str = ""
    canonical_name: str = ""
    entity_type: str = ""
    definition: str = ""
    importance: float = 0.0


@dataclass
class ConceptMapEdge:
    """An edge in a concept map.

    Attributes:
        from_entity: Source entity canonical name.
        to_entity: Target entity canonical name.
        relation: Relation type string.
        label: Human-readable edge label.
    """

    from_entity: str = ""
    to_entity: str = ""
    relation: str = ""
    label: str = ""


@dataclass
class ConceptMapCluster:
    """A cluster in a concept map.

    Attributes:
        name: Cluster label.
        entity_ids: Entity IDs in this cluster.
    """

    name: str = ""
    entity_ids: list[str] = field(default_factory=list)


@dataclass
class ConceptMapPackage:
    """Concept map output - graph of entities and relations.

    Attributes:
        id: Unique package identifier.
        course_config_id: ID of the CourseConfig that produced this.
        generated_at: UTC timestamp of generation.
        output_format: Always "concept_map".
        nodes: Entity nodes.
        edges: Relation edges.
        clusters: Topic clusters.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    course_config_id: str = ""
    generated_at: datetime = field(default_factory=datetime.utcnow)
    output_format: str = "concept_map"

    nodes: list[ConceptMapNode] = field(default_factory=list)
    edges: list[ConceptMapEdge] = field(default_factory=list)
    clusters: list[ConceptMapCluster] = field(default_factory=list)

    def to_dict(self) -> dict:
        """Serialize to dictionary for JSON output."""
        import dataclasses

        def _serialize(obj):
            if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
                result = {}
                for f in dataclasses.fields(obj):
                    val = getattr(obj, f.name)
                    result[f.name] = _serialize(val)
                return result
            elif isinstance(obj, list):
                return [_serialize(item) for item in obj]
            elif isinstance(obj, dict):
                return {k: _serialize(v) for k, v in obj.items()}
            elif isinstance(obj, datetime):
                return obj.isoformat()
            elif hasattr(obj, "value"):  # Enum
                return obj.value
            return obj

        return _serialize(self)
