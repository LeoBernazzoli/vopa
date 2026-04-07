"""Tests for the OIDC auth middleware behavior."""

import pytest

from fastapi import FastAPI, Request
from httpx import ASGITransport, AsyncClient

from backend.config import get_settings
from backend.middleware.auth import OIDCAuthMiddleware, PUBLIC_PATHS


class TestPublicPaths:
    def test_public_paths_include_health(self):
        assert "/health" in PUBLIC_PATHS

    def test_public_paths_include_docs(self):
        assert "/docs" in PUBLIC_PATHS
        assert "/openapi.json" in PUBLIC_PATHS
        assert "/redoc" in PUBLIC_PATHS


class TestMiddlewareDispatch:
    """Test the middleware using a minimal FastAPI app."""

    @pytest.fixture(autouse=True)
    def clear_settings_cache(self):
        get_settings.cache_clear()
        yield
        get_settings.cache_clear()

    @pytest.fixture
    def _app(self):
        app = FastAPI()
        app.add_middleware(OIDCAuthMiddleware)

        @app.get("/health")
        async def health():
            return {"status": "ok"}

        @app.get("/api/v1/protected")
        async def protected(request: Request):
            user = getattr(request.state, "current_user", None)
            return {"user": str(user.id) if user else None}

        return app

    async def test_health_bypasses_auth(self, _app):
        async with AsyncClient(
            transport=ASGITransport(app=_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/health")
            assert resp.status_code == 200

    async def test_local_public_runtime_bypasses_bearer_when_enabled(self, monkeypatch, _app):
        monkeypatch.setenv("LOCAL_PUBLIC_RUNTIME", "true")
        get_settings.cache_clear()

        async with AsyncClient(
            transport=ASGITransport(app=_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/api/v1/protected")
            assert resp.status_code == 200
            assert resp.json() == {"user": None}

    async def test_missing_bearer_returns_401(self, _app):
        async with AsyncClient(
            transport=ASGITransport(app=_app),
            base_url="http://test",
        ) as client:
            resp = await client.get("/api/v1/protected")
            assert resp.status_code == 401
            assert "Missing or invalid" in resp.json()["detail"]

    async def test_invalid_bearer_format_returns_401(self, _app):
        async with AsyncClient(
            transport=ASGITransport(app=_app),
            base_url="http://test",
        ) as client:
            resp = await client.get(
                "/api/v1/protected",
                headers={"Authorization": "Basic abc123"},
            )
            assert resp.status_code == 401

    async def test_options_request_bypasses_auth(self, _app):
        async with AsyncClient(
            transport=ASGITransport(app=_app),
            base_url="http://test",
        ) as client:
            resp = await client.options("/api/v1/protected")
            # OPTIONS requests bypass auth (CORS preflight)
            assert resp.status_code != 401

    async def test_invalid_token_returns_401(self, _app):
        async with AsyncClient(
            transport=ASGITransport(app=_app),
            base_url="http://test",
        ) as client:
            resp = await client.get(
                "/api/v1/protected",
                headers={"Authorization": "Bearer invalid.token.here"},
            )
            assert resp.status_code in (401, 503)
