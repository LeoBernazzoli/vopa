"""User and UserPreferences models."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .base import Base, TimestampMixin, UUIDPrimaryKeyMixin, _utcnow
from .enums import UserRole


class User(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "users"

    zitadel_user_id: Mapped[str] = mapped_column(
        String(255), unique=True, nullable=False
    )
    zitadel_org_id: Mapped[str | None] = mapped_column(String(255), index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    name: Mapped[str | None] = mapped_column(String(100))
    surname: Mapped[str | None] = mapped_column(String(100))
    company: Mapped[str | None] = mapped_column(String(200))
    avatar_url: Mapped[str | None] = mapped_column(String(1000))
    role: Mapped[str] = mapped_column(
        String(20), default=UserRole.USER.value, server_default=text("'user'")
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Relationships
    preferences: Mapped["UserPreferences | None"] = relationship(
        back_populates="user", uselist=False, cascade="all, delete-orphan"
    )
    documents: Mapped[list["Document"]] = relationship(back_populates="user")  # noqa: F821
    projects: Mapped[list["Project"]] = relationship(back_populates="user")  # noqa: F821
    materials: Mapped[list["Material"]] = relationship(back_populates="user")  # noqa: F821


class UserPreferences(Base):
    __tablename__ = "user_preferences"

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    language: Mapped[str] = mapped_column(
        String(10), default="it", server_default=text("'it'")
    )
    default_audience: Mapped[str | None] = mapped_column(String(50))
    default_tone: Mapped[str | None] = mapped_column(String(50))
    default_level: Mapped[str | None] = mapped_column(String(50))
    ui_theme: Mapped[str] = mapped_column(
        String(20), default="light", server_default=text("'light'")
    )
    notifications_enabled: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=text("true")
    )
    preferences_json: Mapped[dict | None] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=_utcnow,
        server_default=text("now()"),
        onupdate=_utcnow,
    )

    # Relationships
    user: Mapped["User"] = relationship(back_populates="preferences")
