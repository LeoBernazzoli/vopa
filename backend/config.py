"""Application settings via pydantic-settings."""

import json
from functools import lru_cache
from typing import Literal

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- App ---
    app_name: str = "VOPA"
    app_version: str = "2.0.0"
    debug: bool = False
    cors_origins: list[str] = ["http://localhost:5173"]
    local_public_runtime: bool = False
    local_public_dev_user_external_id: str = "dev-local-user"
    local_public_dev_org_id: str = "local-public-org"
    local_public_dev_email: str = "dev@local.vopa"
    local_public_dev_name: str = "Local"
    local_public_dev_surname: str = "Demo"
    local_public_dev_project_title: str = "VOPA Public Demo"
    local_public_dev_config_session_name: str = "Public Runtime Config"

    # --- PostgreSQL ---
    database_url: str = "postgresql+asyncpg://vopa:vopa@localhost:5432/vopa"

    # --- Redis ---
    redis_url: str = "redis://localhost:6379/0"

    # --- MinIO ---
    minio_endpoint: str = "localhost:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_secure: bool = False
    # Base URL at which browsers reach the object storage, when it is not
    # MINIO_ENDPOINT: presigned URLs (previews, downloads, images, exports) are
    # signed for it. In the Docker stack the API reaches the server as
    # minio:9000, a name only the containers resolve. Empty: MINIO_ENDPOINT.
    minio_public_url: str = ""
    minio_documents_bucket: str = "vopa-documents"
    minio_images_bucket: str = "vopa-images"
    minio_exports_bucket: str = "vopa-exports"
    minio_knowledge_bucket: str = "vopa-knowledge"

    # --- Object storage backend ---
    # "minio" talks to any S3-compatible server (MinIO, RustFS) with the MINIO_*
    # settings above. "local" keeps the buckets as folders on disk; the local
    # runtime (vopa-local) uses it, so it needs no storage server.
    storage_backend: Literal["minio", "local"] = "minio"
    local_storage_dir: str = ""
    # Base URL of this API, for the signed URLs that serve local files.
    local_storage_public_url: str = "http://127.0.0.1:8001"
    # Key that signs those URLs. The API and the worker must share it.
    local_storage_signing_key: str = ""

    # --- Frontend ---
    # Folder with a Vite build of the frontend, for the API to serve itself. The
    # local runtime sets it; in the Docker stack nginx serves the frontend.
    frontend_dist_dir: str = ""

    # --- Zitadel OIDC ---
    zitadel_issuer: str = "https://auth.vopa.io"
    zitadel_jwks_url: str = ""  # auto-derived from issuer if empty
    zitadel_audience: str = "vopa"
    zitadel_jwks_cache_ttl: int = 3600  # seconds
    zitadel_management_api_url: str = ""  # e.g. https://auth.vopa.io/management/v1
    zitadel_service_user_token: str = ""  # PAT for management API calls (GDPR deletion)

    # --- FalkorDB ---
    falkordb_host: str = "localhost"
    falkordb_port: int = 6380

    # --- ARQ (task queue) ---
    arq_redis_url: str = "redis://localhost:6379/1"

    # --- OpenRouter (LLM) ---
    openrouter_api_key: str = ""
    generation_model: str = "anthropic/claude-sonnet-4.6"
    analysis_model: str = "anthropic/claude-haiku-4-5-20251001"
    vision_analysis_model: str = "google/gemini-3.1-flash-lite-preview"

    # --- Embedding ---
    openai_api_key: str = ""
    embedding_model: str = "text-embedding-3-large"
    embedding_dimension: int = 3072

    @field_validator("cors_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value):
        """Accept JSON array or comma-separated CORS_ORIGINS from env."""
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            raw = value.strip()
            if not raw:
                return ["http://localhost:5173"]
            # JSON-style list: ["http://localhost:5173","http://localhost:3000"]
            if raw.startswith("["):
                try:
                    parsed = json.loads(raw)
                    if isinstance(parsed, list):
                        return [str(item).strip() for item in parsed if str(item).strip()]
                except json.JSONDecodeError:
                    pass
            # CSV-style list: http://localhost:5173,http://localhost:3000
            return [item.strip() for item in raw.split(",") if item.strip()]
        return ["http://localhost:5173"]

    @property
    def effective_jwks_url(self) -> str:
        if self.zitadel_jwks_url:
            return self.zitadel_jwks_url
        return f"{self.zitadel_issuer.rstrip('/')}/.well-known/jwks.json"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
