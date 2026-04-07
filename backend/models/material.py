"""Material, MaterialModule, and ModuleVersion models."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDPrimaryKeyMixin, _utcnow
from .enums import MaterialStatus, MaterialType, VersionSource


class Material(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "materials"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    org_id: Mapped[str | None] = mapped_column(String(255))
    material_type: Mapped[str] = mapped_column(String(50), nullable=False)
    title: Mapped[str | None] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    ckb_id: Mapped[str | None] = mapped_column(String(256))
    package_id: Mapped[str | None] = mapped_column(String(256))
    blueprint_id: Mapped[str | None] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(
        String(30),
        default=MaterialStatus.PENDING.value,
        server_default=text("'pending'"),
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    coverage_score: Mapped[float | None] = mapped_column(Float)
    coverage_report: Mapped[dict | None] = mapped_column(JSONB)
    proposed_structure: Mapped[dict | None] = mapped_column(JSONB)
    module_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    total_duration_minutes: Mapped[int | None] = mapped_column(Integer)
    chat_session_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("chat_sessions.id")
    )
    source_document_ids: Mapped[list[uuid.UUID] | None] = mapped_column(
        ARRAY(UUID(as_uuid=True))
    )
    layout_preset: Mapped[str] = mapped_column(
        String(50), default="editorial", server_default=text("'editorial'")
    )
    search_language: Mapped[str] = mapped_column(
        String(20), default="simple", server_default=text("'simple'")
    )
    generation_stats: Mapped[dict | None] = mapped_column(JSONB)
    brand_settings: Mapped[dict | None] = mapped_column(JSONB)

    # Full-text search vector
    search_vector: Mapped[None] = mapped_column(TSVECTOR, nullable=True)

    # Relationships
    project: Mapped["Project"] = relationship(back_populates="materials")  # noqa: F821
    user: Mapped["User"] = relationship(back_populates="materials")  # noqa: F821
    modules: Mapped[list["MaterialModule"]] = relationship(
        back_populates="material", cascade="all, delete-orphan"
    )
    canonical_state: Mapped["MaterialCanonicalState | None"] = relationship(
        back_populates="material",
        cascade="all, delete-orphan",
        uselist=False,
    )
    exports: Mapped[list["Export"]] = relationship(back_populates="material")  # noqa: F821

    __table_args__ = (
        Index("idx_materials_project", "project_id"),
        Index("idx_materials_user", "user_id"),
        Index("idx_materials_type", "material_type"),
        Index("idx_materials_ckb", "ckb_id"),
        Index("idx_materials_package", "package_id"),
        Index("idx_materials_search", "search_vector", postgresql_using="gin"),
    )


class MaterialModule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "material_modules"

    material_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("materials.id", ondelete="CASCADE"),
        nullable=False,
    )
    canonical_module_id: Mapped[str | None] = mapped_column(String(256))
    order_index: Mapped[int] = mapped_column(Integer, nullable=False)
    title: Mapped[str] = mapped_column(String(500), nullable=False)
    content_md: Mapped[str | None] = mapped_column(Text)
    content_html: Mapped[str | None] = mapped_column(Text)
    base_content_json: Mapped[dict | None] = mapped_column(JSONB)
    base_notes_md: Mapped[str | None] = mapped_column(Text)
    base_speaker_notes_md: Mapped[str | None] = mapped_column(Text)
    content_json: Mapped[dict | None] = mapped_column(JSONB)
    overlay_ops_json: Mapped[list[dict] | None] = mapped_column(JSONB)
    notes_md: Mapped[str | None] = mapped_column(Text)
    speaker_notes_md: Mapped[str | None] = mapped_column(Text)
    assessment: Mapped[dict | None] = mapped_column(JSONB)
    source_entity_ids: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    source_chunk_ids: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    duration_minutes: Mapped[int | None] = mapped_column(Integer)
    bloom_level: Mapped[str | None] = mapped_column(String(30))
    projection_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    is_manually_edited: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=text("false")
    )

    # Full-text search vector
    search_vector: Mapped[None] = mapped_column(TSVECTOR, nullable=True)

    # Relationships
    material: Mapped["Material"] = relationship(back_populates="modules")
    versions: Mapped[list["ModuleVersion"]] = relationship(
        back_populates="module", cascade="all, delete-orphan"
    )

    __table_args__ = (
        Index("idx_modules_material", "material_id", "order_index"),
        Index("idx_modules_canonical", "canonical_module_id"),
        Index("idx_modules_search", "search_vector", postgresql_using="gin"),
    )


class MaterialCanonicalState(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "material_canonical_states"

    material_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("materials.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    ckb_id: Mapped[str] = mapped_column(String(256), nullable=False)
    course_config_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    blueprint_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    package_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    package_id: Mapped[str] = mapped_column(String(256), nullable=False)
    blueprint_id: Mapped[str] = mapped_column(String(256), nullable=False)
    review_state: Mapped[dict | None] = mapped_column(JSONB)
    generation_engine: Mapped[str] = mapped_column(
        String(100),
        default="v15_generation_service",
        server_default=text("'v15_generation_service'"),
        nullable=False,
    )
    package_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )

    material: Mapped["Material"] = relationship(back_populates="canonical_state")

    __table_args__ = (
        Index("idx_material_canonical_material", "material_id"),
        Index("idx_material_canonical_ckb", "ckb_id"),
        Index("idx_material_canonical_package", "package_id"),
    )


class ModuleVersion(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "module_versions"

    module_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("material_modules.id", ondelete="CASCADE"),
        nullable=False,
    )
    version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[str] = mapped_column(String(30), nullable=False)
    content_md: Mapped[str | None] = mapped_column(Text)
    content_html: Mapped[str | None] = mapped_column(Text)
    content_json: Mapped[dict | None] = mapped_column(JSONB)
    notes_md: Mapped[str | None] = mapped_column(Text)
    speaker_notes_md: Mapped[str | None] = mapped_column(Text)
    assessment: Mapped[dict | None] = mapped_column(JSONB)
    restored_from: Mapped[int | None] = mapped_column(Integer)
    instructions: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=text("now()")
    )

    # Relationships
    module: Mapped["MaterialModule"] = relationship(back_populates="versions")

    __table_args__ = (
        Index("idx_versions_module", "module_id", "version_number", unique=False),
        Index(
            "idx_versions_ai",
            "module_id",
            postgresql_where=text("source IN ('ai', 'ai_regenerate')"),
        ),
    )
