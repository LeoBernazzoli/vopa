"""Document image assets extracted during ingestion."""

import uuid

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class DocumentImageAsset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "document_image_assets"

    document_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("documents.id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )

    image_id: Mapped[str] = mapped_column(String(64), nullable=False)
    page: Mapped[int] = mapped_column(Integer, nullable=False)
    image_index: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, server_default=text("0")
    )
    chapter_id: Mapped[str | None] = mapped_column(String(255))
    section_id: Mapped[str | None] = mapped_column(String(255))
    heading: Mapped[str | None] = mapped_column(String(1000))

    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    phash: Mapped[str | None] = mapped_column(String(64))
    duplicate_of_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("document_image_assets.id", ondelete="SET NULL"),
    )
    occurrence_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )
    occurrences: Mapped[list | None] = mapped_column(JSONB)
    decorative_candidate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )

    minio_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    artifact_path: Mapped[str | None] = mapped_column(String(1000))
    mime_type: Mapped[str] = mapped_column(
        String(100), nullable=False, default="image/png", server_default=text("'image/png'")
    )
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)

    analysis_model: Mapped[str | None] = mapped_column(String(120))
    analysis_version: Mapped[str | None] = mapped_column(String(40))
    analysis_status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="pending", server_default=text("'pending'")
    )
    analysis_confidence: Mapped[float | None] = mapped_column(Float)
    visual_type: Mapped[str | None] = mapped_column(String(40))
    description_short: Mapped[str | None] = mapped_column(Text)
    description_detailed: Mapped[str | None] = mapped_column(Text)
    ocr_text: Mapped[str | None] = mapped_column(Text)
    candidate_entities: Mapped[list | None] = mapped_column(JSONB)
    analysis_warnings: Mapped[list | None] = mapped_column(JSONB)
    nearby_text_window: Mapped[str | None] = mapped_column(Text)

    document: Mapped["Document"] = relationship(back_populates="image_assets")  # noqa: F821
    duplicate_of: Mapped["DocumentImageAsset | None"] = relationship(
        remote_side="DocumentImageAsset.id"
    )

    __table_args__ = (
        Index("idx_doc_image_assets_document", "document_id"),
        Index("idx_doc_image_assets_user", "user_id"),
        Index("idx_doc_image_assets_sha256", "sha256"),
        Index("idx_doc_image_assets_image_id", "image_id"),
    )
