"""V14 Course Configuration Models."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional
from uuid import uuid4

from vopa.v14.models.enums import (
    AssessmentStyle,
    BloomLevel,
    CheckFrequency,
    CourseDifficulty,
    CourseStatus,
    InteractionLevel,
    Seniority,
    Tone,
    VoiceFlexibility,
    DocumentPriority,
)
from vopa.v14.models.admin import AdminInstructions


@dataclass
class Audience:
    """Target audience for the course."""

    role: str = "learner"
    seniority: Seniority = Seniority.ENTRY
    department: Optional[str] = None
    assumed_knowledge: list[str] = field(default_factory=list)
    learning_context: Optional[str] = None


@dataclass
class ScopeDocument:
    """A document in the course scope."""

    document_id: str = ""
    priority: DocumentPriority = DocumentPriority.PRIMARY


@dataclass
class Scope:
    """Course scope definition."""

    source_documents: list[ScopeDocument] = field(default_factory=list)
    include_topics: Optional[list[str]] = None
    exclude_topics: Optional[list[str]] = None
    context_topics: Optional[list[str]] = None


@dataclass
class ModuleFormat:
    """Module format configuration."""

    include_hook: bool = True
    include_practice: bool = True
    include_recap: bool = True
    check_frequency: CheckFrequency = CheckFrequency.PER_MODULE


@dataclass
class Structure:
    """Course structure configuration."""

    max_modules: int = 5
    target_duration_minutes: int = 30
    difficulty: CourseDifficulty = CourseDifficulty.BASE
    max_bloom_level: BloomLevel = BloomLevel.ANALYZE
    module_format: ModuleFormat = field(default_factory=ModuleFormat)


@dataclass
class VoiceConfig:
    """Voice agent configuration."""

    tone: Tone = Tone.FRIENDLY
    interaction_level: InteractionLevel = InteractionLevel.MEDIUM
    persona_name: Optional[str] = None
    flexibility: VoiceFlexibility = VoiceFlexibility.BALANCED


@dataclass
class CourseAssessment:
    """Assessment configuration."""

    passing_score: float = 0.7
    retry_on_fail: bool = True
    max_retries: int = 2
    assessment_style: AssessmentStyle = AssessmentStyle.MIXED


@dataclass
class CourseConfig:
    """Complete course configuration set by admin."""

    # Identity
    id: str = field(default_factory=lambda: str(uuid4()))
    title: str = ""
    description: Optional[str] = None
    language: str = "it"
    created_by: str = ""
    created_at: datetime = field(default_factory=datetime.utcnow)
    status: CourseStatus = CourseStatus.DRAFT

    # Target audience
    audience: Audience = field(default_factory=Audience)

    # Scope
    scope: Scope = field(default_factory=Scope)

    # Structure
    structure: Structure = field(default_factory=Structure)

    # Voice agent config
    voice: VoiceConfig = field(default_factory=VoiceConfig)

    # Assessment
    assessment: CourseAssessment = field(default_factory=CourseAssessment)

    # V15: Output format and admin control
    output_format: str = "full_course"
    admin_instructions: AdminInstructions | str = ""
    admin_prompt_section: str = ""

    def validate(self) -> list[str]:
        """Validate config and return list of errors."""
        from vopa.v14.generation.output_profiles import VALID_OUTPUT_FORMATS

        errors: list[str] = []

        if self.output_format not in VALID_OUTPUT_FORMATS:
            errors.append(
                f"output_format must be one of {sorted(VALID_OUTPUT_FORMATS)}, "
                f"got '{self.output_format}'"
            )

        if self.structure.max_modules < 2 or self.structure.max_modules > 10:
            errors.append("max_modules must be between 2 and 10")

        if self.structure.target_duration_minutes < 10 or self.structure.target_duration_minutes > 120:
            errors.append("target_duration_minutes must be between 10 and 120")

        if not self.scope.source_documents:
            errors.append("At least one source document is required")

        primary_docs = [d for d in self.scope.source_documents if d.priority == DocumentPriority.PRIMARY]
        if not primary_docs:
            errors.append("At least one primary source document is required")

        if self.assessment.passing_score < 0.5 or self.assessment.passing_score > 1.0:
            errors.append("passing_score must be between 0.5 and 1.0")

        return errors

    def get_warnings(self) -> list[str]:
        """Return non-blocking warnings about the config."""
        warnings: list[str] = []

        bloom_levels = list(BloomLevel)
        if self.audience.seniority == Seniority.ENTRY:
            apply_idx = bloom_levels.index(BloomLevel.APPLY)
            current_idx = bloom_levels.index(self.structure.max_bloom_level)
            if current_idx > apply_idx:
                warnings.append(
                    "Per entry-level, max_bloom_level > apply potrebbe essere troppo avanzato"
                )

        if (
            self.structure.target_duration_minutes < 15
            and self.structure.max_modules > 5
        ):
            warnings.append(
                "Per duration < 15min con > 5 moduli, i moduli saranno molto corti"
            )

        return warnings
