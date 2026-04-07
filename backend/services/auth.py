"""Auth service — helpers for OIDC user management."""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.user import User, UserPreferences


async def get_user_by_id(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    result = await db.execute(select(User).where(User.id == user_id))
    return result.scalar_one_or_none()


async def get_user_by_zitadel_id(db: AsyncSession, zitadel_id: str) -> User | None:
    result = await db.execute(
        select(User).where(User.zitadel_user_id == zitadel_id)
    )
    return result.scalar_one_or_none()


async def deactivate_user(db: AsyncSession, user: User) -> None:
    """Soft-delete a user (GDPR account deletion).

    Sets deleted_at for 30-day grace period tracking and anonymises PII.
    """
    user.is_active = False
    user.deleted_at = datetime.now(timezone.utc)
    user.email = f"deleted-{user.id}@deleted.local"
    user.name = None
    user.surname = None
    user.company = None
    user.avatar_url = None
    await db.commit()


async def ensure_preferences(db: AsyncSession, user: User) -> UserPreferences:
    """Return existing preferences or create default ones."""
    result = await db.execute(
        select(UserPreferences).where(UserPreferences.user_id == user.id)
    )
    prefs = result.scalar_one_or_none()
    if prefs is None:
        prefs = UserPreferences(user_id=user.id)
        db.add(prefs)
        await db.commit()
        await db.refresh(prefs)
    return prefs
