"""OrgQuota model."""

from datetime import datetime

from sqlalchemy import BigInteger, DateTime, Integer, String, Text, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base, _utcnow


class OrgQuota(Base):
    __tablename__ = "org_quotas"

    org_id: Mapped[str] = mapped_column(String(255), primary_key=True)
    # Storage limits
    max_documents: Mapped[int | None] = mapped_column(Integer)
    max_storage_bytes: Mapped[int | None] = mapped_column(BigInteger)
    # Generation limits
    max_generations_per_month: Mapped[int | None] = mapped_column(Integer)
    max_modules_per_generation: Mapped[int | None] = mapped_column(Integer)
    # AI limits
    max_tokens_per_month: Mapped[int | None] = mapped_column(BigInteger)
    allowed_models: Mapped[list[str] | None] = mapped_column(ARRAY(Text))
    # User limits
    max_users: Mapped[int | None] = mapped_column(Integer)
    max_projects: Mapped[int | None] = mapped_column(Integer)
    # Usage counters
    current_documents: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    current_storage_bytes: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default=text("0")
    )
    current_generations_this_month: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    current_tokens_this_month: Mapped[int] = mapped_column(
        BigInteger, default=0, server_default=text("0")
    )
    current_users: Mapped[int] = mapped_column(
        Integer, default=0, server_default=text("0")
    )
    month_reset_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    plan_name: Mapped[str] = mapped_column(
        String(50), default="unlimited", server_default=text("'unlimited'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=text("now()"),
        onupdate=_utcnow,
    )
