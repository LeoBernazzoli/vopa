"""Project-level canonical knowledge base artifact metadata."""

import uuid

from sqlalchemy import ForeignKey, Index, Integer, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ProjectKnowledgeBase(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "project_knowledge_bases"

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
    )
    ckb_id: Mapped[str] = mapped_column(String(256), nullable=False)
    status: Mapped[str] = mapped_column(
        String(30),
        default="ready",
        server_default=text("'ready'"),
        nullable=False,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        server_default=text("1"),
        nullable=False,
    )
    storage_path: Mapped[str] = mapped_column(String(1000), nullable=False)
    metadata_json: Mapped[dict] = mapped_column(JSONB, nullable=False)
    document_ids: Mapped[list[str] | None] = mapped_column(JSONB)
    graph_name: Mapped[str | None] = mapped_column(String(255))
    ingestion_stats_json: Mapped[dict | None] = mapped_column(JSONB)

    project: Mapped["Project"] = relationship(back_populates="knowledge_base")  # noqa: F821

    __table_args__ = (
        Index("idx_project_knowledge_project", "project_id"),
        Index("idx_project_knowledge_ckb", "ckb_id"),
    )
