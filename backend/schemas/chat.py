"""Pydantic v2 schemas for chat endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChatSessionCreate(BaseModel):
    session_type: str = "general"  # general | configuration


class ChatSessionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    title: str | None = None
    session_type: str = "general"
    config_state: dict | None = None
    config_status: str | None = None
    material_id: uuid.UUID | None = None
    message_count: int = 0
    last_message_at: datetime | None = None
    created_at: datetime


class ChatMessageCreate(BaseModel):
    content: str
    document_context: str | None = None  # module block summary (editor phase only)
    active_section: str | None = None  # title of the active section


class ChatMessageRead(BaseModel):
    model_config = ConfigDict(from_attributes=True, populate_by_name=True)

    id: uuid.UUID
    session_id: uuid.UUID
    role: str  # user | assistant | system
    content: str
    message_type: str = "text"
    metadata: dict | None = Field(None, alias="metadata_")
    created_at: datetime


class ConfigState(BaseModel):
    material_type: str | None = None
    collected: dict = {}
    pending_questions: list[str] = []
    current_config: dict = {}


class ConfigApproveResponse(BaseModel):
    material_id: str
    job_id: str
    status: str
