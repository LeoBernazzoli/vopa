"""Tests for the local public runtime bootstrap flow."""

from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from backend.config import Settings
from backend.dependencies import get_current_user


@pytest.mark.asyncio
async def test_get_current_user_returns_persisted_dev_user_when_local_public_runtime_enabled(db):
    request = SimpleNamespace(state=SimpleNamespace())
    settings = Settings(
        _env_file=None,
        local_public_runtime=True,
    )

    user = await get_current_user(request, db=db, settings=settings)

    assert user.zitadel_user_id == "dev-local-user"
    assert user.zitadel_org_id == "local-public-org"
    assert user.email == "dev@local.vopa"


@pytest.mark.asyncio
async def test_bootstrap_reuses_existing_dev_user_project_and_session(db):
    from backend.services.dev_bootstrap import ensure_local_public_runtime_context

    settings = Settings(
        _env_file=None,
        local_public_runtime=True,
    )

    payload1 = await ensure_local_public_runtime_context(db, settings)
    payload2 = await ensure_local_public_runtime_context(db, settings)

    assert payload1["user"].id == payload2["user"].id
    assert payload1["project"].id == payload2["project"].id
    assert payload1["configuration_session"].id == payload2["configuration_session"].id


@pytest.mark.asyncio
async def test_bootstrap_creates_configuration_session_for_dev_project(db):
    from backend.services.dev_bootstrap import ensure_local_public_runtime_context

    settings = Settings(
        _env_file=None,
        local_public_runtime=True,
    )

    payload = await ensure_local_public_runtime_context(db, settings)

    assert payload["project"].title == "VOPA Public Demo"
    assert payload["configuration_session"].session_type == "configuration"
    assert payload["configuration_session"].project_id == payload["project"].id
    assert payload["configuration_session"].user_id == payload["user"].id


@pytest.mark.asyncio
async def test_dev_bootstrap_returns_context_when_local_public_runtime_enabled(db, monkeypatch):
    from backend.dependencies import get_db
    from backend.routers import dev

    monkeypatch.setenv("LOCAL_PUBLIC_RUNTIME", "true")

    app = FastAPI()
    app.include_router(dev.router)

    async def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/dev/bootstrap")

    assert resp.status_code == 200
    body = resp.json()
    assert body["local_public_runtime"] is True
    assert body["project"]["title"] == "VOPA Public Demo"
    assert body["configuration_session"]["session_type"] == "configuration"


@pytest.mark.asyncio
async def test_dev_bootstrap_fails_closed_when_disabled(db, monkeypatch):
    from backend.dependencies import get_db
    from backend.routers import dev

    monkeypatch.delenv("LOCAL_PUBLIC_RUNTIME", raising=False)

    app = FastAPI()
    app.include_router(dev.router)

    async def _get_db():
        yield db

    app.dependency_overrides[get_db] = _get_db

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get("/api/v1/dev/bootstrap")

    assert resp.status_code == 404
