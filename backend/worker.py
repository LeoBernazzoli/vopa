"""ARQ worker configuration for VOPA v2 background jobs.

Start with: arq backend.worker.WorkerSettings
"""

from urllib.parse import urlparse

from arq.connections import RedisSettings

from backend.config import get_settings


def _redis_settings_from_url(url: str) -> RedisSettings:
    """Parse a redis:// URL into ARQ RedisSettings."""
    parsed = urlparse(url)
    return RedisSettings(
        host=parsed.hostname or "localhost",
        port=parsed.port or 6379,
        database=int(parsed.path.lstrip("/") or "0"),
        password=parsed.password,
    )


async def process_document(ctx: dict, document_id: str, pipeline_version: str = "15.3") -> dict:
    """Background job: run the ingestion pipeline for a document."""
    from backend.services.ingest import run_ingestion_pipeline

    return await run_ingestion_pipeline(document_id, pipeline_version=pipeline_version)


async def generate_material(ctx: dict, material_id: str) -> dict:
    """Background job: generate canonical V15-backed educational material."""
    import uuid

    import redis.asyncio as aioredis

    from backend.database import async_session_factory
    from backend.services.material_generation_runtime import (
        generate_material as run_material_generation_runtime,
    )

    redis_conn = aioredis.from_url(_settings.redis_url)
    try:
        async with async_session_factory() as db:
            stats = await run_material_generation_runtime(
                db=db,
                redis_conn=redis_conn,
                material_id=uuid.UUID(material_id),
            )
        return stats
    finally:
        await redis_conn.aclose()


async def regenerate_single_module(
    ctx: dict,
    material_id: str,
    module_id: str,
    request: dict | str | None = None,
) -> dict:
    """Background job: regenerate a single module with a typed regeneration contract."""
    import uuid

    import redis.asyncio as aioredis

    from backend.database import async_session_factory
    from backend.services.material_generation_runtime import (
        regenerate_material_module as run_regenerate_module,
    )

    redis_conn = aioredis.from_url(_settings.redis_url)
    try:
        async with async_session_factory() as db:
            result = await run_regenerate_module(
                db=db,
                redis_conn=redis_conn,
                material_id=uuid.UUID(material_id),
                module_id=uuid.UUID(module_id),
                request=request,
            )
        return result
    finally:
        await redis_conn.aclose()


_settings = get_settings()


class WorkerSettings:
    """ARQ worker settings — imported by `arq backend.worker.WorkerSettings`."""

    redis_settings = _redis_settings_from_url(_settings.arq_redis_url)
    functions = [process_document, generate_material, regenerate_single_module]
    job_timeout = 1800  # 30 minutes per job
    max_jobs = 5
    health_check_interval = 30
