"""VOPA v2 SQLAlchemy models — re-export all models and Base."""

from .audit import AuditLog
from .base import Base
from .chat import ChatMessage, ChatSession
from .document import Document
from .document_image_asset import DocumentImageAsset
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
from .export import Export
from .image import AIImage
from .job import Job
from .material import Material, MaterialCanonicalState, MaterialModule, ModuleVersion
from .project import Project, ProjectDocument
from .project_knowledge import ProjectKnowledgeBase
from .quota import OrgQuota
from .user import User, UserPreferences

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
