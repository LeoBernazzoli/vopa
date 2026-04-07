"""PostgreSQL-backed enums for VOPA v2."""

import enum


class DocumentStatus(str, enum.Enum):
    UPLOADED = "uploaded"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


class MaterialStatus(str, enum.Enum):
    PENDING = "pending"
    KG_CHECK = "kg_check"
    STRUCTURING = "structuring"
    AWAITING_APPROVAL = "awaiting_approval"
    GENERATING = "generating"
    READY = "ready"
    ERROR = "error"


class MaterialType(str, enum.Enum):
    COURSE = "course"
    QUIZ = "quiz"
    SLIDES = "slides"
    FLASHCARDS = "flashcards"
    CHECKLIST = "checklist"
    MAP = "map"


class SessionType(str, enum.Enum):
    GENERAL = "general"
    CONFIGURATION = "configuration"


class ConfigStatus(str, enum.Enum):
    COLLECTING = "collecting"
    READY = "ready"
    APPROVED = "approved"
    GENERATING = "generating"


class MessageRole(str, enum.Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class MessageType(str, enum.Enum):
    TEXT = "text"
    CONFIG_PROPOSAL = "config_proposal"
    STRUCTURE_PROPOSAL = "structure_proposal"
    GENERATION_TRIGGER = "generation_trigger"
    EDIT_COMMAND = "edit_command"


class VersionSource(str, enum.Enum):
    AI = "ai"
    USER = "user"
    AI_REGENERATE = "ai_regenerate"
    RESTORE = "restore"


class UserRole(str, enum.Enum):
    USER = "user"
    ADMIN = "admin"
    ORG_ADMIN = "org_admin"


class JobStatus(str, enum.Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ExportFormat(str, enum.Enum):
    SCORM12 = "scorm12"
    SCORM2004 = "scorm2004"
    PDF = "pdf"
    PPTX = "pptx"
    DOCX = "docx"
    HTML5 = "html5"
    JSON = "json"
    SVG = "svg"
    PNG = "png"


class ExportStatus(str, enum.Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    READY = "ready"
    ERROR = "error"


class ImageStyle(str, enum.Enum):
    EDUCATIONAL = "educational"
    DIAGRAM = "diagram"
    ILLUSTRATION = "illustration"
    ICON = "icon"
