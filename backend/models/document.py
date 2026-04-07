"""Document model."""

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, UUIDPrimaryKeyMixin, _utcnow
from .enums import DocumentStatus


class Document(UUIDPrimaryKeyMixin, Base):
    __tablename__ = "documents"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    org_id: Mapped[str | None] = mapped_column(String(255), index=True)
    filename: Mapped[str] = mapped_column(String(500), nullable=False)
    original_filename: Mapped[str] = mapped_column(String(500), nullable=False)
    mime_type: Mapped[str] = mapped_column(String(100), nullable=False)
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    page_count: Mapped[int | None] = mapped_column(Integer)
    minio_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    status: Mapped[str] = mapped_column(
        String(20),
        default=DocumentStatus.UPLOADED.value,
        server_default=text("'uploaded'"),
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    falkordb_graph_id: Mapped[str | None] = mapped_column(String(100))
    entity_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    relation_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    chunk_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    image_count: Mapped[int] = mapped_column(Integer, default=0, server_default=text("0"))
    classification: Mapped[dict | None] = mapped_column(JSONB)
    detected_language: Mapped[str | None] = mapped_column(String(10))
    search_language: Mapped[str] = mapped_column(
        String(20), default="simple", server_default=text("'simple'")
    )
    pipeline_version: Mapped[str | None] = mapped_column(String(20))
    uploaded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=text("now()")
    )
    processing_started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Full-text search vector
    search_vector: Mapped[None] = mapped_column(TSVECTOR, nullable=True)

    # Relationships
    user: Mapped["User"] = relationship(back_populates="documents")  # noqa: F821
    projects: Mapped[list["Project"]] = relationship(  # noqa: F821
        secondary="project_documents", back_populates="documents"
    )
    image_assets: Mapped[list["DocumentImageAsset"]] = relationship(  # noqa: F821
        back_populates="document",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("idx_documents_user", "user_id"),
        Index("idx_documents_status", "status"),
        Index("idx_documents_search", "search_vector", postgresql_using="gin"),
    )
