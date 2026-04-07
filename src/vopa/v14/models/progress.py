"""V14 Learner Progress Models - Progress tracking and analytics."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from vopa.v14.models.enums import LearnerProgressStatus, ModuleProgressStatus


@dataclass
class ModuleProgress:
    """Progress tracking for a single module."""

    module_id: str = ""
    status: ModuleProgressStatus = ModuleProgressStatus.NOT_STARTED

    assessment_score: Optional[float] = None
    assessment_attempts: int = 0
    beats_completed: int = 0
    beats_total: int = 0

    # Qualitative feedback for L&D dashboard
    misconceptions_detected: list[str] = field(default_factory=list)
    areas_of_difficulty: list[str] = field(default_factory=list)  # entity ids
    areas_of_strength: list[str] = field(default_factory=list)  # entity ids

    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    duration_minutes: int = 0


@dataclass
class LearnerProgress:
    """Overall progress for a learner in a course."""

    learner_id: str = ""
    course_id: str = ""
    started_at: datetime = field(default_factory=datetime.utcnow)
    last_activity: datetime = field(default_factory=datetime.utcnow)
    status: LearnerProgressStatus = LearnerProgressStatus.IN_PROGRESS

    module_progress: list[ModuleProgress] = field(default_factory=list)

    overall_score: float = 0.0
    total_duration_minutes: int = 0
    completion_percentage: float = 0.0


# === Analytics ===


@dataclass
class ModuleDifficulty:
    """Difficulty metrics for a module across all learners."""

    module_id: str = ""
    module_title: str = ""
    average_score: float = 0.0
    retry_rate: float = 0.0


@dataclass
class MisconceptionFrequency:
    """Frequency of a misconception across learners."""

    misconception_id: str = ""
    description: str = ""
    frequency: float = 0.0
    in_module: str = ""


@dataclass
class DropoutPoint:
    """Where learners tend to drop out."""

    module_id: str = ""
    module_title: str = ""
    beat_sequence: Optional[int] = None
    dropout_rate: float = 0.0


@dataclass
class CourseAnalytics:
    """Aggregated analytics for a course."""

    course_id: str = ""
    total_learners: int = 0
    completion_rate: float = 0.0
    average_score: float = 0.0
    average_duration_minutes: float = 0.0

    hardest_modules: list[ModuleDifficulty] = field(default_factory=list)
    most_common_misconceptions: list[MisconceptionFrequency] = field(default_factory=list)

    average_interactions_per_module: float = 0.0
    dropout_points: list[DropoutPoint] = field(default_factory=list)
