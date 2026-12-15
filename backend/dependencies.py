"""Common FastAPI dependencies for VOPA v2."""

from collections.abc import AsyncGenerator
from typing import Annotated

import redis.asyncio as aioredis
from fastapi import Depends, Request
from miniopy_async import Minio
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import Settings, get_settings
from backend.database import get_async_session
from backend.models.user import User
from backend.services.dev_bootstrap import ensure_local_public_runtime_user

# ---------------------------------------------------------------------------
# Database session
# ---------------------------------------------------------------------------


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_async_session():
        yield session


DB = Annotated[AsyncSession, Depends(get_db)]

# ---------------------------------------------------------------------------
# Redis
# ---------------------------------------------------------------------------

_redis_pool: aioredis.Redis | None = None


async def init_redis(settings: Settings) -> None:
    global _redis_pool
    _redis_pool = aioredis.from_url(
        settings.redis_url,
        decode_responses=True,
    )


async def close_redis() -> None:
    global _redis_pool
    if _redis_pool:
        await _redis_pool.aclose()
        _redis_pool = None


async def get_redis() -> aioredis.Redis:
    if _redis_pool is None:
        raise RuntimeError("Redis pool not initialised — call init_redis first")
    return _redis_pool


Redis = Annotated[aioredis.Redis, Depends(get_redis)]

# ---------------------------------------------------------------------------
# MinIO
# ---------------------------------------------------------------------------

_minio_client: Minio | None = None


def init_minio(settings: Settings) -> None:
    global _minio_client
    _minio_client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
    )


def get_minio() -> Minio:
    if _minio_client is None:
        raise RuntimeError("MinIO client not initialised — call init_minio first")
    return _minio_client


MinIO = Annotated[Minio, Depends(get_minio)]

# ---------------------------------------------------------------------------
# Current user (extracted from OIDC token by middleware)
# ---------------------------------------------------------------------------


async def get_current_user(
    request: Request,
    db: DB,
    settings: Settings = Depends(get_settings),
) -> User:
    user: User | None = getattr(request.state, "current_user", None)
    if user is None and settings.local_public_runtime:
        user = await ensure_local_public_runtime_user(db, settings)
    if user is None:
        from fastapi import HTTPException, status

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]
