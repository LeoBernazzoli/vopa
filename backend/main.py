"""VOPA v2 FastAPI application factory."""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from backend.config import get_settings
from backend.dependencies import close_redis, init_minio, init_redis
from backend.middleware.auth import OIDCAuthMiddleware
from backend.routers import auth, chat, dev, documents, health, materials, projects, search, users
from backend.services.local_object_store import LOCAL_FILES_ROUTE

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Startup/shutdown lifecycle: init DB pool, Redis, object storage."""
    settings = get_settings()

    # Startup
    await init_redis(settings)
    init_minio(settings)
    from backend.dependencies import get_minio
    from backend.services.storage import ensure_buckets

    await ensure_buckets(get_minio())
    logger.info("VOPA v2 backend started (debug=%s)", settings.debug)

    yield

    # Shutdown
    await close_redis()
    from backend.database import engine

    await engine.dispose()
    logger.info("VOPA v2 backend shut down")


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        lifespan=lifespan,
    )

    # --- Middleware stack (last added = first executed) ---

    # OIDC auth (added first → innermost)
    app.add_middleware(OIDCAuthMiddleware)

    # Security headers
    @app.middleware("http")
    async def security_headers(request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        # The frontend previews stored files in an iframe. MinIO's presigned URLs
        # allow that, so the local store's signed URLs do too; a file served as
        # it is has nothing to click-jack.
        if not request.url.path.startswith(f"{LOCAL_FILES_ROUTE}/"):
            response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response

    # Request size limit (100 MB)
    @app.middleware("http")
    async def limit_request_size(request, call_next):
        max_size = 100 * 1024 * 1024
        content_length = request.headers.get("content-length")
        if content_length and int(content_length) > max_size:
            return JSONResponse(status_code=413, content={"detail": "Request too large"})
        return await call_next(request)

    # CORS (added last → outermost, so CORS headers are always present)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        # Dev-safe fallback to prevent localhost/127.0.0.1 mismatch issues.
        allow_origin_regex=r"^https?://(localhost|127\.0\.0\.1)(:\d+)?$",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # --- Routers ---
    app.include_router(health.router)
    app.include_router(dev.router)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(documents.router)
    app.include_router(projects.router)
    app.include_router(materials.router)
    app.include_router(chat.router)
    app.include_router(search.router)
    if settings.storage_backend == "local":
        from backend.routers import local_files

        app.include_router(local_files.router)

    # The built frontend, when the API serves it itself (local runtime). Its
    # catch-all route must come after every API route.
    if settings.frontend_dist_dir:
        from backend.frontend_static import mount_frontend

        mount_frontend(app, Path(settings.frontend_dist_dir))

    return app


app = create_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=8001, reload=True)
