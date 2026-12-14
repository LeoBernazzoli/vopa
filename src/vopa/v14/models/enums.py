"""V14 Enums - All enumeration types for the VOPA V14 system."""

from enum import Enum

# === CKB Enums ===


class DocumentStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    INDEXED = "indexed"
    ERROR = "error"


class DocumentFormat(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    MD = "md"
    HTML = "html"
    PPTX = "pptx"
    TXT = "txt"


class EntityType(str, Enum):
    CONCEPT = "concept"
    PROCEDURE = "procedure"
    TERM = "term"
    ROLE = "role"
    TOOL = "tool"
    POLICY = "policy"
    METRIC = "metric"
    REFERENCE = "reference"
    PERSON = "person"
    WORK = "work"
    GENRE = "genre"
    MOVEMENT = "movement"
    EVENT = "event"
    INSTITUTION = "institution"
    PLACE = "place"


class RelationType(str, Enum):
    IS_A = "is_a"
    PREREQUISITE = "prerequisite"
    PART_OF = "part_of"
    RELATED_TO = "related_to"
    USES = "uses"
    EXAMPLE_OF = "example_of"
    CAUSES = "causes"
    CONTRASTS_WITH = "contrasts_with"


class PrerequisiteStrength(str, Enum):
    HARD = "hard"
    SOFT = "soft"


class HierarchyType(str, Enum):
    DOMAIN = "domain"
    CATEGORY = "category"
    SUBCATEGORY = "subcategory"
    TOPIC = "topic"


class ZoneType(str, Enum):
    """Layout zone type from document parser (e.g., dots.ocr)."""

    MAIN_CONTENT = "main_content"
    HEADING = "heading"
    FOOTNOTE = "footnote"
    CAPTION = "caption"
    TABLE = "table"
    FORMULA = "formula"
    SKIP = "skip"


# === Course Config Enums ===


class CourseStatus(str, Enum):
    DRAFT = "draft"
    GENERATING = "generating"
    READY = "ready"
    PUBLISHED = "published"
    ARCHIVED = "archived"


class Seniority(str, Enum):
    ENTRY = "entry"
    JUNIOR = "junior"
    MID = "mid"
    SENIOR = "senior"
    MANAGER = "manager"


class DocumentPriority(str, Enum):
    PRIMARY = "primary"
    SUPPORTING = "supporting"


class CourseDifficulty(str, Enum):
    BASE = "base"
    INTERMEDIATE = "intermediate"
    ADVANCED = "advanced"


class BloomLevel(str, Enum):
    REMEMBER = "remember"
    UNDERSTAND = "understand"
    APPLY = "apply"
    ANALYZE = "analyze"
    EVALUATE = "evaluate"
    CREATE = "create"


class CheckFrequency(str, Enum):
    PER_CONCEPT = "per_concept"
    PER_MODULE = "per_module"
    END_ONLY = "end_only"


class Tone(str, Enum):
    FRIENDLY = "friendly"
    PROFESSIONAL = "professional"
    COACHING = "coaching"
    FORMAL = "formal"


class InteractionLevel(str, Enum):
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


class VoiceFlexibility(str, Enum):
    STRICT = "strict"
    BALANCED = "balanced"
    ADAPTIVE = "adaptive"


class AssessmentStyle(str, Enum):
    QUIZ = "quiz"
    CONVERSATIONAL = "conversational"
    MIXED = "mixed"


# === Blueprint Enums ===


class BlueprintStatus(str, Enum):
    DRAFT = "draft"
    APPROVED = "approved"
    REJECTED = "rejected"


# === Runtime Package Enums ===


class HookType(str, Enum):
    SCENARIO = "scenario"
    QUESTION = "question"
    STORY = "story"
    STAT = "stat"


class BeatType(str, Enum):
    HOOK = "hook"
    TEACH = "teach"
    EXAMPLE = "example"
    CHECK = "check"
    PRACTICE = "practice"
    RECAP = "recap"
    BRIDGE = "bridge"


class VerificationMethod(str, Enum):
    QUESTION = "question"
    DEMONSTRATION = "demonstration"
    EXPLANATION = "explanation"


class InteractionAction(str, Enum):
    NEXT_BEAT = "next_beat"
    PRAISE_AND_NEXT = "praise_and_next"
    ELABORATE = "elaborate"
    HINT = "hint"
    REPHRASE = "rephrase"
    CORRECT = "correct"
    RETEACH = "reteach"
    SIMPLIFY = "simplify"


class MisconceptionCategory(str, Enum):
    TERMINOLOGY_CONFUSION = "terminology_confusion"
    OVERSIMPLIFICATION = "oversimplification"
    PRIOR_KNOWLEDGE_INTERFERENCE = "prior_knowledge_interference"
    PROCEDURAL_ERRORS = "procedural_errors"
    CAUSAL_MISATTRIBUTION = "causal_misattribution"
    ANACHRONISM = "anachronism"
    FALSE_ANALOGY = "false_analogy"


class OutputFormat(str, Enum):
    FULL_COURSE = "full_course"
    EXERCISES_ONLY = "exercises_only"
    CONCEPT_MAP = "concept_map"
    REMEDIAL = "remedial"
    DEEP_DIVE = "deep_dive"
    SUMMARY = "summary"


class FallbackApproach(str, Enum):
    ANALOGY = "analogy"
    SIMPLIFICATION = "simplification"
    EXAMPLE = "example"
    CONTRAST = "contrast"


# === Learner Progress Enums ===


class LearnerProgressStatus(str, Enum):
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    ABANDONED = "abandoned"


class ModuleProgressStatus(str, Enum):
    NOT_STARTED = "not_started"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    FAILED = "failed"
