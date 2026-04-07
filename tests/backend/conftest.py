"""Test fixtures for VOPA v2 backend tests.

Uses SQLite (aiosqlite) in-memory for fast, isolated tests.
Mocks Redis, MinIO, and OIDC auth.
"""

import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import JSON, StaticPool
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles
from sqlalchemy import BigInteger
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, ARRAY, INET
from sqlalchemy.types import TypeDecorator

# ---------------------------------------------------------------------------
# SQLite DDL overrides for PostgreSQL-specific column types
# ---------------------------------------------------------------------------

@compiles(JSONB, "sqlite")
def _compile_jsonb(type_, compiler, **kw):
    return "JSON"


@compiles(TSVECTOR, "sqlite")
def _compile_tsvector(type_, compiler, **kw):
    return "TEXT"


@compiles(ARRAY, "sqlite")
def _compile_array(type_, compiler, **kw):
    return "JSON"


@compiles(INET, "sqlite")
def _compile_inet(type_, compiler, **kw):
    return "VARCHAR(45)"


@compiles(BigInteger, "sqlite")
def _compile_bigint(type_, compiler, **kw):
    """SQLite only auto-increments INTEGER PK columns, not BIGINT."""
    return "INTEGER"


class _SQLiteArrayJSON(TypeDecorator):
    """Serialize PostgreSQL ARRAY values into SQLite JSON columns for tests."""

    impl = JSON
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return _json_safe(value)


def _json_safe(value):
    if isinstance(value, uuid.UUID):
        return str(value)
    if isinstance(value, list):
        return [_json_safe(item) for item in value]
    if isinstance(value, tuple):
        return [_json_safe(item) for item in value]
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    return value


# ---------------------------------------------------------------------------
# Import models (this triggers metadata creation) and strip PG defaults
# ---------------------------------------------------------------------------

from backend.models.base import Base  # noqa: E402
from backend.models import (  # noqa: E402
    User, UserPreferences, Document, Project, ProjectDocument,
    ChatSession, ChatMessage, Material, MaterialModule, ModuleVersion,
    Job, Export, AIImage, OrgQuota, AuditLog,
)

# Remove server_default expressions that use PG-only functions so that
# SQLite's CREATE TABLE succeeds.  Python-level defaults still apply.
_PG_FUNCS = ("now()", "gen_random_uuid()", "::jsonb", "::json")
for _table in Base.metadata.tables.values():
    for _col in _table.columns:
        if isinstance(_col.type, ARRAY):
            _col.type = _SQLiteArrayJSON()
        if _col.server_default is not None:
            try:
                _sd = str(_col.server_default.arg)
            except (AttributeError, TypeError):
                _sd = ""
            if any(f in _sd for f in _PG_FUNCS) or _sd in ("true", "false"):
                _col.server_default = None

# ---------------------------------------------------------------------------
# Engine & session
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def engine():
    """Per-test in-memory SQLite database with all tables created."""
    eng = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with eng.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield eng
    await eng.dispose()


@pytest_asyncio.fixture
async def db(engine):
    """Per-test async session."""
    factory = async_sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False,
    )
    async with factory() as session:
        yield session

# ---------------------------------------------------------------------------
# Mock external services
# ---------------------------------------------------------------------------

@pytest.fixture
def mock_redis():
    r = AsyncMock()
    r.get.return_value = None
    r.set.return_value = True
    r.delete.return_value = True
    r.publish.return_value = 1
    return r


@pytest.fixture
def mock_minio():
    m = AsyncMock()
    m.put_object = AsyncMock()
    m.get_object = AsyncMock()
    m.remove_object = AsyncMock()
    m.bucket_exists = AsyncMock(return_value=True)
    m.make_bucket = AsyncMock()
    m.presigned_get_object = AsyncMock(return_value="http://minio/presigned-url")
    return m


@pytest.fixture(autouse=True)
def _mock_document_infra(monkeypatch):
    """Keep document router tests hermetic: no live Redis/Falkor access."""

    class _FakeArqPool:
        async def enqueue_job(self, *args, **kwargs):
            return SimpleNamespace(job_id="job-test-001")

        async def aclose(self):
            return None

    class _FakeGraph:
        def query(self, *args, **kwargs):
            return SimpleNamespace(result_set=[])

    class _FakeFalkorClient:
        def select_graph(self, *args, **kwargs):
            return _FakeGraph()

    async def _fake_create_pool(*args, **kwargs):
        return _FakeArqPool()

    monkeypatch.setattr("backend.routers.documents.create_pool", _fake_create_pool)
    monkeypatch.setattr("backend.routers.documents.fdb_get_entities", lambda *args, **kwargs: [])
    monkeypatch.setattr("backend.routers.documents.fdb_get_relations", lambda *args, **kwargs: [])
    monkeypatch.setattr("backend.routers.documents.fdb_get_client", lambda *args, **kwargs: _FakeFalkorClient())


@pytest.fixture(autouse=True)
def _reset_settings():
    """Clear the lru_cache on get_settings so each test starts fresh."""
    from backend.config import get_settings
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()

# ---------------------------------------------------------------------------
# Sample data fixtures
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def test_user(db):
    user = User(
        zitadel_user_id="zit-test-001",
        zitadel_org_id="org-test-001",
        email="test@example.com",
        name="Test",
        surname="User",
        role="user",
        is_active=True,
        last_login_at=datetime.now(timezone.utc),
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


@pytest_asyncio.fixture
async def test_project(db, test_user):
    project = Project(
        user_id=test_user.id,
        org_id=test_user.zitadel_org_id,
        title="Test Project",
        description="A test project",
    )
    db.add(project)
    await db.commit()
    await db.refresh(project)
    return project


@pytest_asyncio.fixture
async def test_document(db, test_user):
    doc = Document(
        user_id=test_user.id,
        org_id=test_user.zitadel_org_id,
        filename="test-doc.pdf",
        original_filename="test-doc.pdf",
        mime_type="application/pdf",
        size_bytes=2048,
        minio_path=f"{test_user.id}/documents/{uuid.uuid4()}/test-doc.pdf",
        status="uploaded",
    )
    db.add(doc)
    await db.commit()
    await db.refresh(doc)
    return doc


@pytest_asyncio.fixture
async def test_material(db, test_user, test_project):
    material = Material(
        project_id=test_project.id,
        user_id=test_user.id,
        org_id=test_user.zitadel_org_id,
        material_type="course",
        title="Test Course",
        config={"objectives": "Learn testing", "audience": "developers"},
        status="pending",
    )
    db.add(material)
    await db.commit()
    await db.refresh(material)
    return material

# ---------------------------------------------------------------------------
# HTTP test client (no OIDC middleware, dependencies overridden)
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def client(db, test_user, mock_redis, mock_minio):
    from fastapi import FastAPI
    from backend.routers import (
        health, auth, users, documents, projects, materials, chat, search,
    )
    from backend.dependencies import get_db, get_current_user, get_redis, get_minio

    app = FastAPI(title="VOPA Test")
    app.include_router(health.router)
    app.include_router(auth.router)
    app.include_router(users.router)
    app.include_router(documents.router)
    app.include_router(projects.router)
    app.include_router(materials.router)
    app.include_router(chat.router)
    app.include_router(search.router)

    async def _get_db():
        yield db

    async def _get_user():
        return test_user

    async def _get_redis():
        return mock_redis

    def _get_minio():
        return mock_minio

    app.dependency_overrides[get_db] = _get_db
    app.dependency_overrides[get_current_user] = _get_user
    app.dependency_overrides[get_redis] = _get_redis
    app.dependency_overrides[get_minio] = _get_minio

    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
    ) as ac:
        yield ac
