"""Tests for backend.config.Settings."""

from backend.config import Settings, get_settings


class TestSettings:
    def test_defaults(self):
        s = Settings(
            _env_file=None,
            database_url="sqlite:///:memory:",
        )
        assert s.app_name == "VOPA"
        assert s.app_version == "2.0.0"
        assert s.debug is False
        assert "http://localhost:5173" in s.cors_origins

    def test_redis_url_default(self):
        s = Settings(_env_file=None)
        assert s.redis_url == "redis://localhost:6379/0"

    def test_minio_defaults(self):
        s = Settings(_env_file=None)
        assert s.minio_endpoint == "localhost:9000"
        assert s.minio_documents_bucket == "vopa-documents"
        assert s.minio_images_bucket == "vopa-images"
        assert s.minio_exports_bucket == "vopa-exports"
        assert s.minio_knowledge_bucket == "vopa-knowledge"
        assert s.minio_secure is False

    def test_effective_jwks_url_auto_derived(self):
        s = Settings(_env_file=None, zitadel_issuer="https://auth.example.com")
        assert s.effective_jwks_url == "https://auth.example.com/.well-known/jwks.json"

    def test_effective_jwks_url_explicit(self):
        s = Settings(
            _env_file=None,
            zitadel_jwks_url="https://custom.example.com/jwks",
        )
        assert s.effective_jwks_url == "https://custom.example.com/jwks"

    def test_effective_jwks_url_strips_trailing_slash(self):
        s = Settings(_env_file=None, zitadel_issuer="https://auth.example.com/")
        assert s.effective_jwks_url == "https://auth.example.com/.well-known/jwks.json"

    def test_model_defaults(self):
        s = Settings(_env_file=None)
        assert "claude-sonnet" in s.generation_model
        assert "claude-haiku" in s.analysis_model

    def test_local_public_runtime_defaults_disabled(self):
        s = Settings(_env_file=None)
        assert s.local_public_runtime is False
        assert s.local_public_dev_user_external_id == "dev-local-user"
        assert s.local_public_dev_org_id == "local-public-org"
        assert s.local_public_dev_project_title == "VOPA Public Demo"

    def test_local_public_runtime_env_contract(self, monkeypatch):
        monkeypatch.setenv("LOCAL_PUBLIC_RUNTIME", "true")
        monkeypatch.setenv("LOCAL_PUBLIC_DEV_USER_EXTERNAL_ID", "portfolio-dev")
        s = Settings(_env_file=None)
        assert s.local_public_runtime is True
        assert s.local_public_dev_user_external_id == "portfolio-dev"

    def test_compose_style_env_names_are_respected(self, monkeypatch):
        monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://vopa:vopa@postgres:5432/vopa")
        monkeypatch.setenv("REDIS_URL", "redis://redis:6379/0")
        monkeypatch.setenv("ARQ_REDIS_URL", "redis://redis:6379/1")
        monkeypatch.setenv("FALKORDB_HOST", "falkordb")
        monkeypatch.setenv("FALKORDB_PORT", "6379")
        monkeypatch.setenv("MINIO_ENDPOINT", "minio:9000")
        monkeypatch.setenv("MINIO_DOCUMENTS_BUCKET", "vopa-documents")
        monkeypatch.setenv("MINIO_IMAGES_BUCKET", "vopa-images")
        monkeypatch.setenv("MINIO_EXPORTS_BUCKET", "vopa-exports")
        monkeypatch.setenv("MINIO_KNOWLEDGE_BUCKET", "vopa-knowledge")
        s = Settings(_env_file=None)
        assert s.database_url.startswith("postgresql+asyncpg://")
        assert s.redis_url.endswith("/0")
        assert s.arq_redis_url.endswith("/1")
        assert s.falkordb_host == "falkordb"
        assert s.falkordb_port == 6379
        assert s.minio_endpoint == "minio:9000"
        assert s.minio_documents_bucket == "vopa-documents"
        assert s.minio_images_bucket == "vopa-images"
        assert s.minio_exports_bucket == "vopa-exports"
        assert s.minio_knowledge_bucket == "vopa-knowledge"

    def test_get_settings_returns_same_instance(self):
        s1 = get_settings()
        s2 = get_settings()
        assert s1 is s2
