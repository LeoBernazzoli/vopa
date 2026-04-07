"""V15 Voice Delivery Models - Voice agent delivery layer.

This module defines the delivery-specific models for the voice agent.
These are separated from the knowledge layer (``runtime.py``) so that
the ``CoursePackage`` remains renderer-agnostic.

The ``VoiceRenderer`` transforms a ``CoursePackage`` into a
``VoiceRuntimePackage`` using these models.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from uuid import uuid4

from vopa.v14.models.enums import InteractionAction


# === Interaction Models (moved from runtime.py) ===


@dataclass
class InteractionBranch:
    """A branch in the beat interaction tree.

    Attributes:
        action: What the agent does next (NEXT_BEAT, REPEAT, FALLBACK, etc.).
        message_hint: Optional text hint the agent can use for this branch.
    """

    action: InteractionAction = InteractionAction.NEXT_BEAT
    message_hint: Optional[str] = None


@dataclass
class EvaluationCriteria:
    """Criteria for evaluating learner responses to check/practice beats.

    Attributes:
        must_mention: Key points the learner must mention for a correct answer.
        should_mention: Desirable but not strictly required points.
        red_flags: Phrases/patterns indicating a misconception.
    """

    must_mention: list[str] = field(default_factory=list)
    should_mention: list[str] = field(default_factory=list)
    red_flags: list[str] = field(default_factory=list)


@dataclass
class PartialBranch(InteractionBranch):
    """Branch for partial responses.

    Attributes:
        missing_points: Specific points the learner omitted.
    """

    missing_points: list[str] = field(default_factory=list)


@dataclass
class IncorrectBranch(InteractionBranch):
    """Branch for incorrect responses.

    Attributes:
        fallback_id: ID of a FallbackExplanation to use for re-teaching.
    """

    fallback_id: Optional[str] = None


@dataclass
class BeatInteraction:
    """Adaptive branching for interactive beats (CHECK, PRACTICE).

    The voice agent uses this to decide how to respond based on the learner's
    answer quality.

    Attributes:
        prompt: The question/prompt the agent asks the learner.
        evaluation_criteria: How to judge the learner's response.
        on_correct: Action when learner answers correctly.
        on_partial: Action when learner partially answers.
        on_incorrect: Action when learner answers incorrectly.
    """

    prompt: str = ""
    evaluation_criteria: EvaluationCriteria = field(default_factory=EvaluationCriteria)
    on_correct: InteractionBranch = field(default_factory=InteractionBranch)
    on_partial: PartialBranch = field(default_factory=PartialBranch)
    on_incorrect: IncorrectBranch = field(default_factory=IncorrectBranch)


# === Voice Delivery Config ===


@dataclass
class VoiceDeliveryConfig:
    """Configuration for voice agent delivery rendering.

    Attributes:
        agent_name: Name of the voice agent persona.
        persona_description: Personality and style description.
        interaction_level: Frequency of questions (low/medium/high).
        pacing: Delivery speed (slow/moderate/fast).
        language: ISO 639-1 language code.
        analogy_style: Style for analogies (everyday/academic/professional).
        error_handling_style: How to handle errors (gentle/direct/socratic).
    """

    agent_name: str = "Tutor"
    persona_description: str = ""
    interaction_level: str = "medium"
    pacing: str = "moderate"
    language: str = "it"
    analogy_style: str = "everyday"
    error_handling_style: str = "gentle"


# === Voice Beat & Module ===


@dataclass
class VoiceBeat:
    """A voice-rendered beat with delivery instructions.

    Attributes:
        source_beat_id: ID of the source Beat in CoursePackage.
        agent_directive: Instruction for the agent on what to say/do.
        pacing: Pacing hints (duration, pauses).
        interaction: Adaptive branching logic for interactive beats.
    """

    source_beat_id: str = ""
    agent_directive: str = ""
    pacing: dict = field(default_factory=lambda: {
        "duration_seconds": 60,
        "pause_after": False,
    })
    interaction: Optional[BeatInteraction] = None


@dataclass
class VoiceModule:
    """A voice-rendered module with delivery instructions.

    Attributes:
        source_module_id: ID of the source CourseModule.
        module_prompt: System prompt for the voice agent during this module.
        voice_beats: Voice-rendered beats.
    """

    source_module_id: str = ""
    module_prompt: str = ""
    voice_beats: list[VoiceBeat] = field(default_factory=list)


# === Voice Runtime Package ===


@dataclass
class VoiceRuntimePackage:
    """Complete voice agent delivery package.

    Produced by VoiceRenderer from a CoursePackage + VoiceDeliveryConfig.

    Attributes:
        id: Unique package identifier.
        source_package_id: ID of the source CoursePackage.
        generated_at: UTC timestamp of generation.
        voice_config: Voice delivery configuration used.
        agent_system_prompt: Global system prompt for the voice agent.
        modules: Voice-rendered modules with agent directives.
    """

    id: str = field(default_factory=lambda: str(uuid4()))
    source_package_id: str = ""
    generated_at: datetime = field(default_factory=datetime.utcnow)
    voice_config: VoiceDeliveryConfig = field(default_factory=VoiceDeliveryConfig)
    agent_system_prompt: str = ""
    modules: list[VoiceModule] = field(default_factory=list)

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
