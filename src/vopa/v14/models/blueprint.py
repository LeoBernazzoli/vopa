"""V14 Blueprint Models - Course structure checkpoint before generation."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional
from uuid import uuid4

from vopa.v14.models.enums import BloomLevel, BlueprintStatus


@dataclass
class ResolvedScope:
    """Scope resolved against the CKB."""

    included_entity_ids: list[str] = field(default_factory=list)
    excluded_entity_ids: list[str] = field(default_factory=list)
    context_entity_ids: list[str] = field(default_factory=list)
    prerequisite_entity_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "included_entity_ids": list(self.included_entity_ids),
            "excluded_entity_ids": list(self.excluded_entity_ids),
            "context_entity_ids": list(self.context_entity_ids),
            "prerequisite_entity_ids": list(self.prerequisite_entity_ids),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ResolvedScope":
        return cls(
            included_entity_ids=list(data.get("included_entity_ids", [])),
            excluded_entity_ids=list(data.get("excluded_entity_ids", [])),
            context_entity_ids=list(data.get("context_entity_ids", [])),
            prerequisite_entity_ids=list(data.get("prerequisite_entity_ids", [])),
        )


@dataclass
class ObjectiveBlueprint:
    """A learning objective in the blueprint."""

    id: str = field(default_factory=lambda: str(uuid4()))
    statement: str = ""
    bloom_level: BloomLevel = BloomLevel.REMEMBER
    source_entity_ids: list[str] = field(default_factory=list)
    source_chunk_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "statement": self.statement,
            "bloom_level": self.bloom_level.value,
            "source_entity_ids": list(self.source_entity_ids),
            "source_chunk_ids": list(self.source_chunk_ids),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ObjectiveBlueprint":
        return cls(
            id=data.get("id", str(uuid4())),
            statement=data.get("statement", ""),
            bloom_level=BloomLevel(data.get("bloom_level", BloomLevel.REMEMBER.value)),
            source_entity_ids=list(data.get("source_entity_ids", [])),
            source_chunk_ids=list(data.get("source_chunk_ids", [])),
        )


@dataclass
class ModuleBlueprint:
    """A module in the blueprint."""

    id: str = field(default_factory=lambda: str(uuid4()))
    sequence_order: int = 0
    title: str = ""
    entity_ids: list[str] = field(default_factory=list)
    objectives: list[ObjectiveBlueprint] = field(default_factory=list)
    prerequisite_module_ids: list[str] = field(default_factory=list)
    estimated_duration_minutes: int = 0
    intro_from_previous: Optional[str] = None
    # V15: Topic groups from module_clusterer (set by pipeline, not serialized)
    topic_groups: list[Any] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "sequence_order": self.sequence_order,
            "title": self.title,
            "entity_ids": list(self.entity_ids),
            "objectives": [o.to_dict() for o in self.objectives],
            "prerequisite_module_ids": list(self.prerequisite_module_ids),
            "estimated_duration_minutes": self.estimated_duration_minutes,
            "intro_from_previous": self.intro_from_previous,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "ModuleBlueprint":
        return cls(
            id=data.get("id", str(uuid4())),
            sequence_order=data.get("sequence_order", 0),
            title=data.get("title", ""),
            entity_ids=list(data.get("entity_ids", [])),
            objectives=[
                ObjectiveBlueprint.from_dict(item)
                for item in data.get("objectives", [])
            ],
            prerequisite_module_ids=list(data.get("prerequisite_module_ids", [])),
            estimated_duration_minutes=data.get("estimated_duration_minutes", 0),
            intro_from_previous=data.get("intro_from_previous"),
        )


@dataclass
class CourseArc:
    """Narrative arc for the course."""

    opening_hook: str = ""
    course_goal: str = ""
    closing_message: str = ""

    def to_dict(self) -> dict:
        return {
            "opening_hook": self.opening_hook,
            "course_goal": self.course_goal,
            "closing_message": self.closing_message,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CourseArc":
        return cls(
            opening_hook=data.get("opening_hook", ""),
            course_goal=data.get("course_goal", ""),
            closing_message=data.get("closing_message", ""),
        )


@dataclass
class CourseBlueprint:
    """Course blueprint - intermediate checkpoint for admin approval."""

    id: str = field(default_factory=lambda: str(uuid4()))
    course_config_id: str = ""
    generated_at: datetime = field(default_factory=datetime.utcnow)
    status: BlueprintStatus = BlueprintStatus.DRAFT
    amendments: list[dict] = field(default_factory=list)
    approved_by: str = ""
    approved_at: datetime | None = None

    # Resolved scope
    resolved_scope: ResolvedScope = field(default_factory=ResolvedScope)

    # Duration estimate
    estimated_duration_minutes: int = 0

    # Module structure
    modules: list[ModuleBlueprint] = field(default_factory=list)

    # Course arc
    course_arc: CourseArc = field(default_factory=CourseArc)

    def approve(self, by: str = "auto") -> None:
        self.status = BlueprintStatus.APPROVED
        self.approved_by = by
        self.approved_at = datetime.utcnow()

    def add_amendment(self, action: str, details: dict) -> None:
        self.amendments.append(
            {
                "timestamp": datetime.utcnow().isoformat(),
                "action": action,
                "details": details,
            }
        )

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "course_config_id": self.course_config_id,
            "generated_at": self.generated_at.isoformat(),
            "status": self.status.value,
            "amendments": list(self.amendments),
            "approved_by": self.approved_by,
            "approved_at": self.approved_at.isoformat() if self.approved_at else None,
            "resolved_scope": self.resolved_scope.to_dict(),
            "estimated_duration_minutes": self.estimated_duration_minutes,
            "modules": [m.to_dict() for m in self.modules],
            "course_arc": self.course_arc.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CourseBlueprint":
        return cls(
            id=data.get("id", str(uuid4())),
            course_config_id=data.get("course_config_id", ""),
            generated_at=(
                datetime.fromisoformat(data["generated_at"])
                if data.get("generated_at")
                else datetime.utcnow()
            ),
            status=BlueprintStatus(data.get("status", BlueprintStatus.DRAFT.value)),
            amendments=list(data.get("amendments", [])),
            approved_by=data.get("approved_by", ""),
            approved_at=(
                datetime.fromisoformat(data["approved_at"])
                if data.get("approved_at")
                else None
            ),
            resolved_scope=ResolvedScope.from_dict(data.get("resolved_scope", {})),
            estimated_duration_minutes=data.get("estimated_duration_minutes", 0),
            modules=[
                ModuleBlueprint.from_dict(item)
                for item in data.get("modules", [])
            ],
            course_arc=CourseArc.from_dict(data.get("course_arc", {})),
        )
