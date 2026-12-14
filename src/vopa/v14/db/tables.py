"""V14 SQLAlchemy ORM models for all CKB, config, blueprint, runtime, and progress tables.

All tables are prefixed with 'v14_' so they can share a database with the
backend's own tables.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from vopa.v14.db.base import Base


def _uuid() -> str:
    return str(uuid4())


def _now() -> datetime:
    return datetime.now(UTC)


# ---------------------------------------------------------------------------
# CKB Tables
# ---------------------------------------------------------------------------


class V14DocumentModel(Base):
    """Source documents registered in the CKB."""

    __tablename__ = "v14_documents"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    source_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    doc_format: Mapped[str] = mapped_column(String(50), nullable=False)
    language: Mapped[str] = mapped_column(String(10), default="it", nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(50), default="pending", nullable=False)
    uploaded_by: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    raw_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )

    # Relationships
    entities: Mapped[list["V14EntityModel"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        foreign_keys="V14EntityModel.first_document_id",
    )
    chunks: Mapped[list["V14ChunkModel"]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )


class V14EntityModel(Base):
    """Entities (concepts, procedures, roles, etc.) in the CKB."""

    __tablename__ = "v14_entities"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    canonical_name: Mapped[str] = mapped_column(
        String(512), nullable=False, unique=True, index=True
    )
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    definition: Mapped[str | None] = mapped_column(Text, nullable=True)
    aliases: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    first_document_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_documents.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )

    # Relationships
    document: Mapped["V14DocumentModel | None"] = relationship(
        back_populates="entities",
        foreign_keys=[first_document_id],
    )
    sources: Mapped[list["V14EntitySourceModel"]] = relationship(
        back_populates="entity",
        cascade="all, delete-orphan",
    )
    outgoing_relations: Mapped[list["V14RelationModel"]] = relationship(
        back_populates="source_entity",
        foreign_keys="V14RelationModel.source_entity_id",
    )
    incoming_relations: Mapped[list["V14RelationModel"]] = relationship(
        back_populates="target_entity",
        foreign_keys="V14RelationModel.target_entity_id",
    )


class V14EntitySourceModel(Base):
    """Tracks which documents contributed to an entity."""

    __tablename__ = "v14_entity_sources"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    entity_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_entities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    document_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    chunk_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    extraction_method: Mapped[str] = mapped_column(
        String(100), default="rule_based", nullable=False
    )
    confidence: Mapped[float] = mapped_column(Float, default=1.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    # Relationships
    entity: Mapped["V14EntityModel"] = relationship(back_populates="sources")


class V14RelationModel(Base):
    """Relations between entities."""

    __tablename__ = "v14_relations"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    source_entity_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_entities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    target_entity_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_entities.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    relation_type: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    strength: Mapped[str] = mapped_column(String(50), default="medium", nullable=False)
    evidence_chunk_id: Mapped[str | None] = mapped_column(UUID(as_uuid=False), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    # Relationships
    source_entity: Mapped["V14EntityModel"] = relationship(
        back_populates="outgoing_relations",
        foreign_keys=[source_entity_id],
    )
    target_entity: Mapped["V14EntityModel"] = relationship(
        back_populates="incoming_relations",
        foreign_keys=[target_entity_id],
    )


class V14ChunkModel(Base):
    """Text chunks indexed in the CKB."""

    __tablename__ = "v14_chunks"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    document_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_documents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    section_title: Mapped[str | None] = mapped_column(String(512), nullable=True)
    sequence_in_document: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    token_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    entity_ids: Mapped[list[str]] = mapped_column(JSONB, default=list, nullable=False)
    # embedding column would be Vector(3072) with pgvector
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    # Relationships
    document: Mapped["V14DocumentModel"] = relationship(back_populates="chunks")


class V14HierarchyNodeModel(Base):
    """Hierarchy nodes for ontology structure."""

    __tablename__ = "v14_hierarchy_nodes"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    entity_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_entities.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    parent_entity_id: Mapped[str | None] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_entities.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    hierarchy_type: Mapped[str] = mapped_column(String(50), default="topic", nullable=False)
    depth: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)


# ---------------------------------------------------------------------------
# Course Config, Blueprint, Runtime Package
# ---------------------------------------------------------------------------


class V14CourseConfigModel(Base):
    """Stored course configurations."""

    __tablename__ = "v14_course_configs"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    title: Mapped[str] = mapped_column(String(512), nullable=False)
    language: Mapped[str] = mapped_column(String(10), default="it", nullable=False)
    status: Mapped[str] = mapped_column(String(50), default="draft", nullable=False)
    config_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_by: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )

    # Relationships
    blueprints: Mapped[list["V14BlueprintModel"]] = relationship(
        back_populates="course_config",
        cascade="all, delete-orphan",
    )


class V14BlueprintModel(Base):
    """Course blueprints (checkpoint for admin review)."""

    __tablename__ = "v14_blueprints"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    course_config_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_course_configs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(50), default="pending_review", nullable=False)
    estimated_duration_minutes: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    modules_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    course_arc_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    resolved_scope_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)
    review_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )

    # Relationships
    course_config: Mapped["V14CourseConfigModel"] = relationship(back_populates="blueprints")
    runtime_packages: Mapped[list["V14RuntimePackageModel"]] = relationship(
        back_populates="blueprint",
        cascade="all, delete-orphan",
    )


class V14RuntimePackageModel(Base):
    """Generated runtime packages (final output for voice agent)."""

    __tablename__ = "v14_runtime_packages"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    course_config_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_course_configs.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    blueprint_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_blueprints.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[str] = mapped_column(String(50), default="1.0", nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    learner_context_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    agent_system_prompt: Mapped[str] = mapped_column(Text, nullable=False)
    glossary_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, nullable=False)
    opening_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    closing_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    modules_json: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )

    # Relationships
    blueprint: Mapped["V14BlueprintModel"] = relationship(back_populates="runtime_packages")


# ---------------------------------------------------------------------------
# Learner Progress
# ---------------------------------------------------------------------------


class V14LearnerProgressModel(Base):
    """Learner progress tracking per course session."""

    __tablename__ = "v14_learner_progress"

    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    learner_id: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    runtime_package_id: Mapped[str] = mapped_column(
        UUID(as_uuid=False),
        ForeignKey("v14_runtime_packages.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(50), default="not_started", nullable=False)
    current_module_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    current_beat_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    modules_progress_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, nullable=False
    )
    overall_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, onupdate=_now, nullable=False
    )


# ---------------------------------------------------------------------------
# WS5 Phase 1: Pipeline Run Metadata (Ontology Layer)
# ---------------------------------------------------------------------------


class V14PipelineRunModel(Base):
    """Pipeline run metadata for WS5 Phase 1 ontology layer tracking."""

    __tablename__ = "v14_pipeline_runs"

    # Run identification
    id: Mapped[str] = mapped_column(UUID(as_uuid=False), primary_key=True, default=_uuid)
    ckb_id: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    run_type: Mapped[str] = mapped_column(String(50), nullable=False)
    status: Mapped[str] = mapped_column(String(50), nullable=False, index=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    # Ontology version tracking
    ontology_uri: Mapped[str] = mapped_column(String(512), nullable=False)
    ontology_version: Mapped[str] = mapped_column(String(50), nullable=False)
    ontology_classes_count: Mapped[int] = mapped_column(Integer, nullable=False)
    ontology_relations_count: Mapped[int] = mapped_column(Integer, nullable=False)

    # SHACL validation configuration
    shacl_version: Mapped[str] = mapped_column(String(50), nullable=False)
    shacl_shapes_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    shacl_constraints_total: Mapped[int] = mapped_column(Integer, nullable=False)
    shacl_blocking_constraints: Mapped[int] = mapped_column(Integer, nullable=False)
    shacl_warning_constraints: Mapped[int] = mapped_column(Integer, nullable=False)

    # Triple metrics
    triples_ingested: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    triples_shacl_passed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    triples_shacl_failed: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    triples_unknown: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Breakdown by relation type
    triples_by_relation: Mapped[dict[str, int]] = mapped_column(JSONB, default=dict, nullable=False)

    # Constraint violation breakdown
    violations_breakdown: Mapped[dict[str, int]] = mapped_column(
        JSONB, default=dict, nullable=False
    )

    # Component versions
    component_versions: Mapped[dict[str, str]] = mapped_column(JSONB, default=dict, nullable=False)

    # Phase 2 readiness flags
    dual_mode_enabled: Mapped[bool] = mapped_column(
        CheckConstraint("dual_mode_enabled IN (0, 1)"), default=False, nullable=False
    )
    kill_switch_active: Mapped[bool] = mapped_column(
        CheckConstraint("kill_switch_active IN (0, 1)"), default=False, nullable=False
    )
    candidate_serving_enabled: Mapped[bool] = mapped_column(
        CheckConstraint("candidate_serving_enabled IN (0, 1)"), default=False, nullable=False
    )

    # Full metadata JSON
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, nullable=False)

    # Audit timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_now, nullable=False
    )
