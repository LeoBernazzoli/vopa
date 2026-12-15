"""Pydantic v2 schemas for material endpoints."""

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class MaterialRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    project_id: uuid.UUID
    material_type: str
    title: str | None = None
    description: str | None = None
    config: dict
    ckb_id: str | None = None
    package_id: str | None = None
    blueprint_id: str | None = None
    status: str = "pending"
    error_message: str | None = None
    module_count: int = 0
    total_duration_minutes: int | None = None
    created_at: datetime
    updated_at: datetime


class MaterialUpdate(BaseModel):
    title: str | None = None
    description: str | None = None


class MaterialCanonicalStateRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    material_id: uuid.UUID
    ckb_id: str
    package_id: str
    blueprint_id: str
    package_version: int
    generation_engine: str
    review_state: dict | None = None
    course_config_json: dict
    blueprint_json: dict
    package_json: dict
    created_at: datetime
    updated_at: datetime


class MaterialProgress(BaseModel):
    """SSE event for material generation progress."""

    step: str  # kg_quality_gate | structure | content | assessment | quality_check
    module: int | None = None
    total: int | None = None
    percent: int  # 0-100
    message: str


class TopicCoverage(BaseModel):
    name: str
    score: float
    entity_count: int = 0
    relation_count: int = 0
    missing_concepts: list[str] = []
    suggestions: list[str] = []


class CoverageResult(BaseModel):
    overall_score: float
    level: str  # green | yellow | red
    topics: list[TopicCoverage] = []
    warnings: list[str] = []
    graph_stats: dict = {}


class StructureRead(BaseModel):
    modules: list[dict]


class StructureModify(BaseModel):
    modules: list[dict]


class ModuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    material_id: uuid.UUID
    order_index: int
    title: str
    canonical_module_id: str | None = None
    base_content_json: dict | None = None
    base_notes_md: str | None = None
    base_speaker_notes_md: str | None = None
    content_md: str | None = None
    content_html: str | None = None
    content_json: dict | None = None
    overlay_ops_json: list[dict] | None = None
    notes_md: str | None = None
    speaker_notes_md: str | None = None
    assessment: dict | None = None
    bloom_level: str | None = None
    duration_minutes: int | None = None
    projection_version: int = 1
    is_manually_edited: bool = False


class ModuleUpdate(BaseModel):
    title: str | None = None
    content_md: str | None = None
    content_html: str | None = None
    content_json: dict | None = None
    notes_md: str | None = None
    speaker_notes_md: str | None = None
    assessment: dict | None = None


class ModuleCreate(BaseModel):
    title: str
    content_md: str | None = None


class ModuleReorder(BaseModel):
    order: list[uuid.UUID]


class CourseEditRequest(BaseModel):
    operation_type: str
    params: dict = Field(default_factory=dict)
    reason: str | None = None


class CourseEditResponse(BaseModel):
    operation: str
    params: dict
    package_id: str
    canonical_state_version: int
    generation_engine: str
    review_state: dict | None = None


BloomLevelLiteral = Literal[
    "remember",
    "understand",
    "apply",
    "analyze",
    "evaluate",
    "create",
]

RegenerationScopeLiteral = Literal[
    "full_module",
    "intro",
    "objectives",
    "beats_subset",
    "assessment_context",
]

RewriteModeLiteral = Literal[
    "refine",
    "expand",
    "compress",
    "reframe",
    "simplify",
    "deepen",
]

PreserveFieldLiteral = Literal[
    "title",
    "objectives",
    "assessment",
    "notes",
    "speaker_notes",
]

RetrievalScopeLiteral = Literal[
    "module_only",
    "module_plus_neighbors",
    "project_context",
]


class SplitModuleRequest(BaseModel):
    split_after_beat_idx: int = Field(ge=0)
    reason: str | None = None


class RenameModuleRequest(BaseModel):
    title: str = Field(min_length=1)
    reason: str | None = None


class MergeModulesRequest(BaseModel):
    module_ids: list[uuid.UUID] = Field(min_length=2)
    reason: str | None = None


class SetModuleBloomTargetRequest(BaseModel):
    bloom_level: BloomLevelLiteral
    reason: str | None = None


class ModuleNotesOverlayRequest(BaseModel):
    notes_md: str | None = None
    reason: str | None = None


class ModuleSpeakerNotesOverlayRequest(BaseModel):
    speaker_notes_md: str | None = None
    reason: str | None = None


class BeatVisualAssetRead(BaseModel):
    id: str | None = None
    document_image_asset_id: str
    image_id: str | None = None
    source_document_id: str | None = None
    page: int | None = None
    caption: str | None = None
    alt_text: str | None = None
    selection_mode: str = "auto"
    analysis_confidence: float | None = None
    source_heading: str | None = None


class BeatVisualAssetWarningRead(BaseModel):
    type: str
    module_id: str
    old_beat_id: str
    reason: str
    dropped_asset_document_image_asset_id: str | None = None


class BeatVisualAssetUpdateRequest(BaseModel):
    document_image_asset_id: uuid.UUID
    caption: str | None = None
    alt_text: str | None = None
    reason: str | None = None


class BeatImageCandidateRead(BaseModel):
    document_image_asset_id: str
    image_id: str | None = None
    source_document_id: str | None = None
    page: int | None = None
    caption: str | None = None
    alt_text: str | None = None
    analysis_confidence: float | None = None
    source_heading: str | None = None
    selected: bool = False
    content_url: str | None = None


class BeatImageCandidateBeatRead(BaseModel):
    id: str
    type: str
    topic: str
    visual_asset_state: str
    current_document_image_asset_id: str | None = None


class BeatImageCandidatesResponse(BaseModel):
    module_idx: int
    module_id: str
    beat: BeatImageCandidateBeatRead
    candidates: list[BeatImageCandidateRead] = Field(default_factory=list)
    visual_asset_warnings: list[BeatVisualAssetWarningRead] = Field(default_factory=list)


class RegenerateRequest(BaseModel):
    instructions: str = Field(min_length=1)
    regeneration_scope: RegenerationScopeLiteral = "full_module"
    target_beat_indices: list[int] | None = Field(default=None, min_length=1)
    rewrite_mode: RewriteModeLiteral = "refine"
    preserve: list[PreserveFieldLiteral] = Field(default_factory=list)
    target_bloom_level: BloomLevelLiteral | None = None
    retrieval_scope: RetrievalScopeLiteral = "module_only"
    reason: str | None = None


class RegenerateModuleAcceptedResponse(BaseModel):
    job_id: str
    module_id: uuid.UUID
    instructions: str
    regeneration_scope: RegenerationScopeLiteral
    target_beat_indices: list[int] | None = None
    rewrite_mode: RewriteModeLiteral
    preserve: list[PreserveFieldLiteral] = Field(default_factory=list)
    target_bloom_level: BloomLevelLiteral | None = None
    retrieval_scope: RetrievalScopeLiteral
    reason: str | None = None


class PresentationPatchOperation(BaseModel):
    op: str
    block_id: str | None = None
    after_block_id: str | None = None
    patch: dict | None = None
    block: dict | None = None
    document_json: dict | None = None


class PresentationPatchRequest(BaseModel):
    patch_ops: list[PresentationPatchOperation]
    reason: str | None = None


class ModuleProjectionRead(BaseModel):
    module_id: uuid.UUID
    material_id: uuid.UUID
    canonical_module_id: str | None = None
    title: str
    base_content_json: dict
    base_notes_md: str | None = None
    base_speaker_notes_md: str | None = None
    overlay_ops_json: list[dict] = Field(default_factory=list)
    resolved_content_json: dict
    resolved_content_html: str
    resolved_content_md: str
    resolved_notes_md: str | None = None
    resolved_speaker_notes_md: str | None = None
    projection_version: int
    has_overlays: bool = False
    is_manually_edited: bool = False


class SectionProjectionRead(BaseModel):
    module_id: uuid.UUID
    material_id: uuid.UUID
    canonical_module_id: str | None = None
    locator: str
    block_index: int
    block: dict


class RegenerateSectionRequest(BaseModel):
    section_markdown: str
    instructions: str
    context_before: str | None = None
    context_after: str | None = None
    section_html: str | None = None


class RegenerateSectionResponse(BaseModel):
    new_section_markdown: str
    new_section_html: str | None = None


class GenerateBlockRequest(BaseModel):
    block_type: str  # paragraph, quiz_mc, columns, callout, etc.
    instructions: str  # "Quiz sulla sicurezza nei cantieri"
    section_context: str | None = None  # content of the current section
    document_summary: str | None = None  # summary of all blocks in the module


class GenerateBlockResponse(BaseModel):
    block: dict  # Complete block JSON matching DocumentBlock types


class RestoreVersionRequest(BaseModel):
    version_number: int


class ModuleVersionRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    module_id: uuid.UUID
    version_number: int
    source: str  # ai | user | ai_regenerate | restore
    content_md: str | None = None
    content_html: str | None = None
    content_json: dict | None = None
    notes_md: str | None = None
    speaker_notes_md: str | None = None
    assessment: dict | None = None
    restored_from: int | None = None
    instructions: str | None = None
    created_at: datetime


class ModuleVersionSummary(BaseModel):
    """Lightweight version listing (no content)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    version_number: int
    source: str
    restored_from: int | None = None
    created_at: datetime
