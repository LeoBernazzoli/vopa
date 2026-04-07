"""Pydantic v2 schemas for project endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ProjectCreate(BaseModel):
    title: str
    description: str | None = None


class ProjectRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    title: str
    description: str | None = None
    cover_image_url: str | None = None
    document_count: int = 0
    material_count: int = 0
    created_at: datetime
    updated_at: datetime


class ProjectUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    cover_image_url: str | None = None


class ProjectDocumentsAdd(BaseModel):
    document_ids: list[uuid.UUID]
