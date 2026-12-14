"""Pydantic v2 schemas for document endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class DocumentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    filename: str
    original_filename: str
    mime_type: str
    size_bytes: int
    page_count: int | None = None
    status: str = "uploaded"
    error_message: str | None = None
    entity_count: int = 0
    relation_count: int = 0
    chunk_count: int = 0
    image_count: int = 0
    classification: dict | None = None
    detected_language: str | None = None
    pipeline_version: str | None = None
    uploaded_at: datetime
    processed_at: datetime | None = None


class DocumentUploadResponse(BaseModel):
    document_id: uuid.UUID
    job_id: str
    status: str = "uploaded"
    pipeline_version: str | None = None


class DocumentProgress(BaseModel):
    """SSE event for document processing progress."""

    step: str
    stage: str
    progress: int  # 0-100
    message: str


class KnowledgeSummary(BaseModel):
    entity_count: int
    relation_count: int
    chapters: list[dict]
    classification: dict | None = None


class EntityRead(BaseModel):
    id: str
    name: str
    entity_type: str
    chapter: str | None = None
    properties: dict = {}


class RelationRead(BaseModel):
    source_id: str
    target_id: str
    relation_type: str
    properties: dict = {}


class GraphData(BaseModel):
    nodes: list[dict]
    edges: list[dict]
