"""Bridge Material.config into a V15 CourseConfig."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass, field, is_dataclass
from datetime import datetime
from enum import Enum
from typing import Any

from backend.models.material import Material
from vopa.v14.models.admin import AdminInstructions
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
    BloomLevel,
    CheckFrequency,
    CourseDifficulty,
    CourseStatus,
    DocumentPriority,
    InteractionLevel,
    Seniority,
    Tone,
    VoiceFlexibility,
)


@dataclass(slots=True)
class CourseConfigAdapterResult:
    config: CourseConfig
    warnings: list[str] = field(default_factory=list)


_OUTPUT_PROFILE_BY_MATERIAL_TYPE = {
    "course": "full_course",
    "slides": "summary",
    "flashcards": "summary",
    "checklist": "summary",
    "quiz": "exercises_only",
}


def adapt_material_to_course_config(
    material: Material,
    *,
    project_document_ids: Sequence[str] | None = None,
) -> CourseConfigAdapterResult:
    """Map a product-facing Material into the V15 course config contract."""
    config_data = material.config or {}
    warnings: list[str] = []

    selected_doc_ids = [str(doc_id) for doc_id in (material.source_document_ids or [])]
    all_project_doc_ids = [str(doc_id) for doc_id in (project_document_ids or [])]
    source_documents = _build_scope_documents(selected_doc_ids, all_project_doc_ids)
    if not source_documents:
        raise ValueError("Material has no source documents available for generation")

    difficulty = _parse_difficulty(
        _first_non_empty(
            config_data,
            "difficulty",
            "level",
        )
    )
    max_bloom_level = _parse_bloom(
        _first_non_empty(config_data, "max_bloom_level", "bloom_level"),
        default=_default_bloom_for_difficulty(difficulty),
    )

    role = _string_value(
        _first_non_empty(config_data, "role", "target_audience", "audience")
    ) or "learner"
    seniority = _parse_seniority(_first_non_empty(config_data, "seniority", "experience_level"))
    department = _string_value(config_data.get("department"))
    assumed_knowledge = _list_value(
        _first_non_empty(config_data, "assumed_knowledge", "prerequisites")
    )
    learning_context = _string_value(
        _first_non_empty(config_data, "learning_context", "business_context", "use_case")
    )

    max_modules = _coerce_int(
        _first_non_empty(
            config_data,
            "module_count",
            "max_modules",
        ),
        default=material.module_count or _chapter_count(config_data) or 4,
    )
    target_duration_minutes = _coerce_duration_minutes(
        config_data,
        fallback=material.total_duration_minutes or 30,
    )

    tone = _parse_tone(_nested_lookup(config_data, "voice", "tone") or config_data.get("tone"))
    interaction_level = _parse_interaction_level(
        _nested_lookup(config_data, "voice", "interaction_level")
        or _first_non_empty(config_data, "interaction_level", "detail_level")
    )
    flexibility = _parse_flexibility(
        _nested_lookup(config_data, "voice", "flexibility") or config_data.get("flexibility")
    )

    include_hook = _coerce_bool(
        _first_non_empty(config_data, "include_hook"),
        default=True,
    )
    include_practice = _coerce_bool(
        _first_non_empty(config_data, "include_practice"),
        default=True,
    )
    include_recap = _coerce_bool(
        _first_non_empty(config_data, "include_recap"),
        default=True,
    )
    check_frequency = _parse_check_frequency(
        _first_non_empty(config_data, "check_frequency"),
    )

    assessment_style = _parse_assessment_style(
        _nested_lookup(config_data, "assessment", "assessment_style")
        or _first_non_empty(config_data, "assessment_style", "assessment")
    )
    passing_score = _coerce_float(
        _nested_lookup(config_data, "assessment", "passing_score") or config_data.get("passing_score"),
        default=0.7,
    )
    max_retries = _coerce_int(
        _nested_lookup(config_data, "assessment", "max_retries"),
        default=2,
    )
    retry_on_fail = _coerce_bool(
        _nested_lookup(config_data, "assessment", "retry_on_fail"),
        default=True,
    )

    output_format = _resolve_output_format(material.material_type, config_data)
    admin_instructions = _parse_admin_instructions(config_data.get("admin_instructions"))

    course_config = CourseConfig(
        title=material.title or _string_value(config_data.get("title")) or "Untitled material",
        description=_string_value(config_data.get("description")) or material.description,
        language=_string_value(config_data.get("language")) or "it",
        created_by=str(material.user_id),
        created_at=datetime.utcnow(),
        status=CourseStatus.DRAFT,
        audience=Audience(
            role=role,
            seniority=seniority,
            department=department,
            assumed_knowledge=assumed_knowledge,
            learning_context=learning_context,
        ),
        scope=Scope(
            source_documents=source_documents,
            include_topics=_list_or_none(config_data.get("include_topics")),
            exclude_topics=_list_or_none(config_data.get("exclude_topics")),
            context_topics=_list_or_none(config_data.get("context_topics")),
        ),
        structure=Structure(
            max_modules=max(2, min(max_modules, 10)),
            target_duration_minutes=max(10, min(target_duration_minutes, 120)),
            difficulty=difficulty,
            max_bloom_level=max_bloom_level,
            module_format=ModuleFormat(
                include_hook=include_hook,
                include_practice=include_practice,
                include_recap=include_recap,
                check_frequency=check_frequency,
            ),
        ),
        voice=VoiceConfig(
            tone=tone,
            interaction_level=interaction_level,
            persona_name=_nested_lookup(config_data, "voice", "persona_name"),
            flexibility=flexibility,
        ),
        assessment=CourseAssessment(
            passing_score=passing_score,
            retry_on_fail=retry_on_fail,
            max_retries=max_retries,
            assessment_style=assessment_style,
        ),
        output_format=output_format,
        admin_instructions=admin_instructions,
        admin_prompt_section=_string_value(config_data.get("admin_prompt_section")) or "",
    )

    errors = course_config.validate()
    if errors:
        raise ValueError("; ".join(errors))

    warnings.extend(course_config.get_warnings())
    if selected_doc_ids and len(selected_doc_ids) < len(all_project_doc_ids):
        warnings.append(
            "Material uses a scoped document subset inside a project-level CKB bridge"
        )

    return CourseConfigAdapterResult(config=course_config, warnings=warnings)


def serialize_course_config(course_config: CourseConfig) -> dict[str, Any]:
    """Serialize CourseConfig into JSON-safe data."""
    return _serialize(asdict(course_config))


def deserialize_course_config(payload: dict[str, Any]) -> CourseConfig:
    """Rebuild CourseConfig from a persisted JSON-safe payload."""
    audience_data = payload.get("audience") or {}
    scope_data = payload.get("scope") or {}
    structure_data = payload.get("structure") or {}
    module_format_data = structure_data.get("module_format") or {}
    voice_data = payload.get("voice") or {}
    assessment_data = payload.get("assessment") or {}

    course_config = CourseConfig(
        id=_string_value(payload.get("id")) or CourseConfig().id,
        title=_string_value(payload.get("title")) or "",
        description=_string_value(payload.get("description")),
        language=_string_value(payload.get("language")) or "it",
        created_by=_string_value(payload.get("created_by")) or "",
        created_at=_parse_datetime(payload.get("created_at")),
        status=_enum_value(CourseStatus, payload.get("status"), CourseStatus.DRAFT),
        audience=Audience(
            role=_string_value(audience_data.get("role")) or "learner",
            seniority=_enum_value(Seniority, audience_data.get("seniority"), Seniority.ENTRY),
            department=_string_value(audience_data.get("department")),
            assumed_knowledge=_list_value(audience_data.get("assumed_knowledge")),
            learning_context=_string_value(audience_data.get("learning_context")),
        ),
        scope=Scope(
            source_documents=[
                ScopeDocument(
                    document_id=_string_value(item.get("document_id")) or "",
                    priority=_enum_value(
                        DocumentPriority,
                        item.get("priority"),
                        DocumentPriority.PRIMARY,
                    ),
                )
                for item in (scope_data.get("source_documents") or [])
                if isinstance(item, dict)
            ],
            include_topics=_list_or_none(scope_data.get("include_topics")),
            exclude_topics=_list_or_none(scope_data.get("exclude_topics")),
            context_topics=_list_or_none(scope_data.get("context_topics")),
        ),
        structure=Structure(
            max_modules=_coerce_int(structure_data.get("max_modules"), default=5),
            target_duration_minutes=_coerce_int(
                structure_data.get("target_duration_minutes"),
                default=30,
            ),
            difficulty=_enum_value(
                CourseDifficulty,
                structure_data.get("difficulty"),
                CourseDifficulty.BASE,
            ),
            max_bloom_level=_enum_value(
                BloomLevel,
                structure_data.get("max_bloom_level"),
                BloomLevel.ANALYZE,
            ),
            module_format=ModuleFormat(
                include_hook=_coerce_bool(module_format_data.get("include_hook"), default=True),
                include_practice=_coerce_bool(
                    module_format_data.get("include_practice"),
                    default=True,
                ),
                include_recap=_coerce_bool(module_format_data.get("include_recap"), default=True),
                check_frequency=_enum_value(
                    CheckFrequency,
                    module_format_data.get("check_frequency"),
                    CheckFrequency.PER_MODULE,
                ),
            ),
        ),
        voice=VoiceConfig(
            tone=_enum_value(Tone, voice_data.get("tone"), Tone.FRIENDLY),
            interaction_level=_enum_value(
                InteractionLevel,
                voice_data.get("interaction_level"),
                InteractionLevel.MEDIUM,
            ),
            persona_name=_string_value(voice_data.get("persona_name")),
            flexibility=_enum_value(
                VoiceFlexibility,
                voice_data.get("flexibility"),
                VoiceFlexibility.BALANCED,
            ),
        ),
        assessment=CourseAssessment(
            passing_score=_coerce_float(assessment_data.get("passing_score"), default=0.7),
            retry_on_fail=_coerce_bool(assessment_data.get("retry_on_fail"), default=True),
            max_retries=_coerce_int(assessment_data.get("max_retries"), default=2),
            assessment_style=_enum_value(
                AssessmentStyle,
                assessment_data.get("assessment_style"),
                AssessmentStyle.MIXED,
            ),
        ),
        output_format=_string_value(payload.get("output_format")) or "full_course",
        admin_instructions=_parse_admin_instructions(payload.get("admin_instructions")),
        admin_prompt_section=_string_value(payload.get("admin_prompt_section")) or "",
    )

    errors = course_config.validate()
    if errors:
        raise ValueError("; ".join(errors))
    return course_config


def _build_scope_documents(
    selected_doc_ids: Sequence[str],
    project_document_ids: Sequence[str],
) -> list[ScopeDocument]:
    if selected_doc_ids:
        selected_set = list(dict.fromkeys(selected_doc_ids))
        remaining = [doc_id for doc_id in project_document_ids if doc_id not in set(selected_set)]
        return [
            ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY)
            for doc_id in selected_set
        ] + [
            ScopeDocument(document_id=doc_id, priority=DocumentPriority.SUPPORTING)
            for doc_id in remaining
        ]

    doc_ids = list(dict.fromkeys(project_document_ids))
    return [
        ScopeDocument(document_id=doc_id, priority=DocumentPriority.PRIMARY)
        for doc_id in doc_ids
    ]


def _resolve_output_format(material_type: str, config_data: dict[str, Any]) -> str:
    explicit = _string_value(
        _first_non_empty(config_data, "generation_profile", "output_format")
    )
    if explicit:
        return explicit
    return _OUTPUT_PROFILE_BY_MATERIAL_TYPE.get(material_type, "full_course")


def _parse_admin_instructions(value: Any) -> AdminInstructions | str:
    if isinstance(value, dict):
        return AdminInstructions.from_dict(value)
    if isinstance(value, str):
        return value.strip()
    return ""


def _parse_seniority(value: Any) -> Seniority:
    normalized = _normalize_token(value)
    mapping = {
        "entry": Seniority.ENTRY,
        "beginner": Seniority.ENTRY,
        "junior": Seniority.JUNIOR,
        "mid": Seniority.MID,
        "intermediate": Seniority.MID,
        "senior": Seniority.SENIOR,
        "expert": Seniority.MANAGER,
        "manager": Seniority.MANAGER,
        "lead": Seniority.MANAGER,
    }
    return mapping.get(normalized, Seniority.ENTRY)


def _parse_difficulty(value: Any) -> CourseDifficulty:
    normalized = _normalize_token(value)
    mapping = {
        "base": CourseDifficulty.BASE,
        "basic": CourseDifficulty.BASE,
        "entry": CourseDifficulty.BASE,
        "intermedio": CourseDifficulty.INTERMEDIATE,
        "intermediate": CourseDifficulty.INTERMEDIATE,
        "medium": CourseDifficulty.INTERMEDIATE,
        "avanzato": CourseDifficulty.ADVANCED,
        "advanced": CourseDifficulty.ADVANCED,
    }
    return mapping.get(normalized, CourseDifficulty.BASE)


def _parse_bloom(value: Any, *, default: BloomLevel) -> BloomLevel:
    normalized = _normalize_token(value)
    mapping = {
        "remember": BloomLevel.REMEMBER,
        "understand": BloomLevel.UNDERSTAND,
        "apply": BloomLevel.APPLY,
        "analyze": BloomLevel.ANALYZE,
        "evaluate": BloomLevel.EVALUATE,
        "create": BloomLevel.CREATE,
    }
    return mapping.get(normalized, default)


def _default_bloom_for_difficulty(difficulty: CourseDifficulty) -> BloomLevel:
    mapping = {
        CourseDifficulty.BASE: BloomLevel.APPLY,
        CourseDifficulty.INTERMEDIATE: BloomLevel.ANALYZE,
        CourseDifficulty.ADVANCED: BloomLevel.EVALUATE,
    }
    return mapping[difficulty]


def _parse_tone(value: Any) -> Tone:
    normalized = _normalize_token(value)
    mapping = {
        "friendly": Tone.FRIENDLY,
        "professional": Tone.PROFESSIONAL,
        "coaching": Tone.COACHING,
        "formal": Tone.FORMAL,
        "academic": Tone.FORMAL,
    }
    return mapping.get(normalized, Tone.FRIENDLY)


def _parse_interaction_level(value: Any) -> InteractionLevel:
    normalized = _normalize_token(value)
    mapping = {
        "low": InteractionLevel.LOW,
        "minimal": InteractionLevel.LOW,
        "medium": InteractionLevel.MEDIUM,
        "balanced": InteractionLevel.MEDIUM,
        "high": InteractionLevel.HIGH,
        "deep": InteractionLevel.HIGH,
    }
    return mapping.get(normalized, InteractionLevel.MEDIUM)


def _parse_flexibility(value: Any) -> VoiceFlexibility:
    normalized = _normalize_token(value)
    mapping = {
        "strict": VoiceFlexibility.STRICT,
        "balanced": VoiceFlexibility.BALANCED,
        "adaptive": VoiceFlexibility.ADAPTIVE,
        "flexible": VoiceFlexibility.ADAPTIVE,
    }
    return mapping.get(normalized, VoiceFlexibility.BALANCED)


def _parse_check_frequency(value: Any) -> CheckFrequency:
    normalized = _normalize_token(value)
    mapping = {
        "per_concept": CheckFrequency.PER_CONCEPT,
        "per_module": CheckFrequency.PER_MODULE,
        "end_only": CheckFrequency.END_ONLY,
    }
    return mapping.get(normalized, CheckFrequency.PER_MODULE)


def _parse_assessment_style(value: Any) -> AssessmentStyle:
    normalized = _normalize_token(value)
    mapping = {
        "quiz": AssessmentStyle.QUIZ,
        "conversational": AssessmentStyle.CONVERSATIONAL,
        "mixed": AssessmentStyle.MIXED,
        "formative quizzes per module": AssessmentStyle.MIXED,
    }
    return mapping.get(normalized, AssessmentStyle.MIXED)


def _coerce_duration_minutes(config_data: dict[str, Any], *, fallback: int) -> int:
    minutes = _coerce_int(
        _first_non_empty(
            config_data,
            "total_duration_minutes",
            "duration_total_min",
            "estimated_completion_time",
        ),
        default=0,
    )
    if minutes > 0:
        return minutes

    hours = _coerce_float(
        _first_non_empty(config_data, "total_duration_hours"),
        default=0.0,
    )
    if hours > 0:
        return max(1, int(round(hours * 60)))

    return fallback


def _chapter_count(config_data: dict[str, Any]) -> int:
    chapters = config_data.get("chapters")
    if isinstance(chapters, list) and chapters:
        return len(chapters)
    return 0


def _first_non_empty(config_data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = config_data.get(key)
        if value not in (None, "", [], {}):
            return value
    return None


def _nested_lookup(config_data: dict[str, Any], parent: str, key: str) -> Any:
    node = config_data.get(parent)
    if isinstance(node, dict):
        return node.get(key)
    return None


def _coerce_int(value: Any, *, default: int) -> int:
    if value in (None, "", []):
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, (int, float)):
        return int(value)
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _coerce_float(value: Any, *, default: float) -> float:
    if value in (None, "", []):
        return default
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).strip().replace(",", "."))
    except (TypeError, ValueError):
        return default


def _coerce_bool(value: Any, *, default: bool) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    normalized = _normalize_token(value)
    if normalized in {"true", "1", "yes", "y", "si"}:
        return True
    if normalized in {"false", "0", "no", "n"}:
        return False
    return default


def _list_value(value: Any) -> list[str]:
    if value in (None, ""):
        return []
    if isinstance(value, list):
        return [str(item).strip() for item in value if str(item).strip()]
    if isinstance(value, str):
        return [part.strip() for part in value.split(",") if part.strip()]
    return [str(value).strip()]


def _list_or_none(value: Any) -> list[str] | None:
    items = _list_value(value)
    return items or None


def _string_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        cleaned = value.strip()
        return cleaned or None
    return str(value).strip() or None


def _normalize_token(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip().lower().replace("-", "_").replace(" ", "_")


def _parse_datetime(value: Any) -> datetime:
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value)
        except ValueError:
            return datetime.utcnow()
    return datetime.utcnow()


def _enum_value(enum_cls: type[Enum], value: Any, default: Enum) -> Enum:
    if isinstance(value, enum_cls):
        return value
    normalized = _string_value(value)
    if not normalized:
        return default
    try:
        return enum_cls(normalized)
    except ValueError:
        return default


def _serialize(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if is_dataclass(value):
        return {key: _serialize(val) for key, val in asdict(value).items()}
    if isinstance(value, dict):
        return {str(key): _serialize(val) for key, val in value.items()}
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    return value
