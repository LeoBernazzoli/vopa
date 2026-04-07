"""Quota checking and increment service for VOPA v2."""

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.quota import OrgQuota

# Maps quota_type → (limit column, counter column)
_QUOTA_MAP: dict[str, tuple[str, str]] = {
    "documents": ("max_documents", "current_documents"),
    "storage_bytes": ("max_storage_bytes", "current_storage_bytes"),
    "generations_month": ("max_generations_per_month", "current_generations_this_month"),
    "tokens_month": ("max_tokens_per_month", "current_tokens_this_month"),
    "users": ("max_users", "current_users"),
}


async def _get_quota(db: AsyncSession, org_id: str) -> OrgQuota | None:
    stmt = select(OrgQuota).where(OrgQuota.org_id == org_id)
    result = await db.execute(stmt)
    return result.scalar_one_or_none()


def _add_one_month(dt: datetime) -> datetime:
    """Advance a datetime by one calendar month."""
    month = dt.month % 12 + 1
    year = dt.year + (1 if dt.month == 12 else 0)
    # Clamp day to valid range for the target month
    import calendar
    max_day = calendar.monthrange(year, month)[1]
    day = min(dt.day, max_day)
    return dt.replace(year=year, month=month, day=day)


async def _maybe_reset_monthly(db: AsyncSession, quota: OrgQuota) -> None:
    """Reset monthly counters if past the reset date."""
    if quota.month_reset_at and datetime.now(timezone.utc) >= quota.month_reset_at:
        quota.current_generations_this_month = 0
        quota.current_tokens_this_month = 0
        quota.month_reset_at = _add_one_month(quota.month_reset_at)
        await db.flush()


async def check_quota(
    db: AsyncSession, org_id: str, quota_type: str, *, amount: int = 1
) -> None:
    """Raise HTTPException(429) if the org has exceeded the given quota.

    If the limit column is NULL the quota is unlimited (no check).
    """
    if quota_type not in _QUOTA_MAP:
        raise ValueError(f"Unknown quota type: {quota_type}")

    quota = await _get_quota(db, org_id)
    if quota is None:
        # No quota row → no limits enforced
        return

    # Reset monthly counters if needed
    if quota_type in ("generations_month", "tokens_month"):
        await _maybe_reset_monthly(db, quota)

    limit_col, counter_col = _QUOTA_MAP[quota_type]
    limit_value = getattr(quota, limit_col)

    # NULL limit → unlimited
    if limit_value is None:
        return

    current_value = getattr(quota, counter_col)

    if current_value + amount > limit_value:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "quota_exceeded",
                "quota": quota_type,
                "current": current_value,
                "limit": limit_value,
            },
        )


async def increment_quota(
    db: AsyncSession, org_id: str, quota_type: str, amount: int = 1
) -> None:
    """Increment a quota counter after a successful operation."""
    if quota_type not in _QUOTA_MAP:
        raise ValueError(f"Unknown quota type: {quota_type}")

    quota = await _get_quota(db, org_id)
    if quota is None:
        return

    _, counter_col = _QUOTA_MAP[quota_type]
    current = getattr(quota, counter_col)
    setattr(quota, counter_col, current + amount)
    await db.flush()


async def decrement_quota(
    db: AsyncSession, org_id: str, quota_type: str, amount: int = 1
) -> None:
    """Decrement a quota counter (e.g. on document deletion)."""
    if quota_type not in _QUOTA_MAP:
        raise ValueError(f"Unknown quota type: {quota_type}")

    quota = await _get_quota(db, org_id)
    if quota is None:
        return

    _, counter_col = _QUOTA_MAP[quota_type]
    current = getattr(quota, counter_col)
    setattr(quota, counter_col, max(0, current - amount))
    await db.flush()
