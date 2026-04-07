"""VOPA v2 SQLAlchemy models — re-export all models and Base."""

from .base import Base
from .user import User, UserPreferences
from .document import Document
from .document_image_asset import DocumentImageAsset
from .project import Project, ProjectDocument
from .project_knowledge import ProjectKnowledgeBase
from .chat import ChatSession, ChatMessage
from .material import Material, MaterialCanonicalState, MaterialModule, ModuleVersion
from .job import Job
from .export import Export
from .image import AIImage
from .quota import OrgQuota
from .audit import AuditLog
from .enums import (
    ConfigStatus,
    DocumentStatus,
    ExportFormat,
    ExportStatus,
    ImageStyle,
    JobStatus,
    MaterialStatus,
    MaterialType,
    MessageRole,
    MessageType,
    SessionType,
    UserRole,
    VersionSource,
)

__all__ = [
    "Base",
    # Models
    "User",
    "UserPreferences",
    "Document",
    "DocumentImageAsset",
    "Project",
    "ProjectDocument",
    "ProjectKnowledgeBase",
    "ChatSession",
    "ChatMessage",
    "Material",
    "MaterialCanonicalState",
    "MaterialModule",
    "ModuleVersion",
    "Job",
    "Export",
    "AIImage",
    "OrgQuota",
    "AuditLog",
    # Enums
    "ConfigStatus",
    "DocumentStatus",
    "ExportFormat",
    "ExportStatus",
    "ImageStyle",
    "JobStatus",
    "MaterialStatus",
    "MaterialType",
    "MessageRole",
    "MessageType",
    "SessionType",
    "UserRole",
    "VersionSource",
]
