"""The API in the local runtime: signed local files, the built frontend, and sign-in rules."""

import io
from urllib.parse import urlsplit

import pytest
from httpx import ASGITransport, AsyncClient

from backend.config import get_settings
from backend.services.local_object_store import LocalObjectStore


def _configure(monkeypatch, **values):
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    get_settings.cache_clear()


def _client(app):
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://127.0.0.1:8765")


@pytest.fixture
def frontend_dist(tmp_path):
    dist = tmp_path / "dist-local"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text('<!doctype html><div id="root"></div>')
    (dist / "assets" / "app.js").write_text("console.log('vopa')")
    (dist / "favicon.svg").write_text("<svg/>")
    (tmp_path / "secret.txt").write_text("outside the build")
    return dist


@pytest.fixture
def local_store(tmp_path):
    return LocalObjectStore(
        tmp_path / "storage", public_url="http://127.0.0.1:8765", signing_key="test-key"
    )


def _local_app(monkeypatch, store, tmp_path, *, local_public_runtime="false"):
    _configure(
        monkeypatch,
        STORAGE_BACKEND="local",
        LOCAL_STORAGE_DIR=str(tmp_path / "storage"),
        LOCAL_STORAGE_SIGNING_KEY="test-key",
        LOCAL_PUBLIC_RUNTIME=local_public_runtime,
    )
    from backend.dependencies import get_minio
    from backend.main import create_app

    app = create_app()
    app.dependency_overrides[get_minio] = lambda: store
    return app


async def test_signed_url_serves_the_file_without_a_session(monkeypatch, tmp_path, local_store):
    await local_store.make_bucket("vopa-images")
    await local_store.put_object("vopa-images", "u1/img/a.png", io.BytesIO(b"\x89PNG"), 4)
    url = await local_store.presigned_get_object("vopa-images", "u1/img/a.png")
    app = _local_app(monkeypatch, local_store, tmp_path)  # sign-in is on

    async with _client(app) as client:
        response = await client.get(urlsplit(url).path + "?" + urlsplit(url).query)
        tampered = await client.get(urlsplit(url).path + "?expires=9999999999&signature=bad")
        missing = await client.get("/api/v1/local-files/vopa-images/u1/img/a.png")
        health = await client.get("/health")

    assert response.status_code == 200
    assert response.content == b"\x89PNG"
    assert response.headers["content-type"] == "image/png"
    # The frontend shows stored files in an iframe, as with MinIO's presigned URLs.
    assert "x-frame-options" not in response.headers
    assert health.headers["x-frame-options"] == "DENY"
    assert tampered.status_code == 403
    assert missing.status_code == 403


async def test_signed_url_sets_the_download_name(monkeypatch, tmp_path, local_store):
    await local_store.make_bucket("vopa-exports")
    await local_store.put_object("vopa-exports", "m1/course.zip", io.BytesIO(b"PK"), 2)
    url = await local_store.presigned_get_object(
        "vopa-exports",
        "m1/course.zip",
        response_headers={"response-content-disposition": 'attachment; filename="course.zip"'},
    )
    app = _local_app(monkeypatch, local_store, tmp_path, local_public_runtime="true")

    async with _client(app) as client:
        response = await client.get(url)

    assert response.status_code == 200
    assert response.headers["content-disposition"] == 'attachment; filename="course.zip"'


async def test_stored_files_run_no_script_in_the_app_origin(monkeypatch, tmp_path, local_store):
    await local_store.make_bucket("vopa-documents")
    page = b"<script>fetch('/api/v1/documents')</script>"
    await local_store.put_object("vopa-documents", "u1/page.html", io.BytesIO(page), len(page))
    await local_store.put_object("vopa-documents", "u1/doc.pdf", io.BytesIO(b"%PDF-1.4"), 8)
    html_url = await local_store.presigned_get_object("vopa-documents", "u1/page.html")
    pdf_url = await local_store.presigned_get_object("vopa-documents", "u1/doc.pdf")
    app = _local_app(monkeypatch, local_store, tmp_path)

    async with _client(app) as client:
        html = await client.get(urlsplit(html_url).path + "?" + urlsplit(html_url).query)
        pdf = await client.get(urlsplit(pdf_url).path + "?" + urlsplit(pdf_url).query)

    assert html.status_code == 200
    assert html.headers["content-type"].startswith("text/html")
    assert html.headers["content-security-policy"] == "sandbox"
    # Browsers do not display a PDF in a sandboxed document.
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert "content-security-policy" not in pdf.headers


async def test_local_files_route_exists_only_with_local_storage(monkeypatch):
    _configure(monkeypatch, STORAGE_BACKEND="minio", LOCAL_PUBLIC_RUNTIME="true")
    from backend.main import create_app

    async with _client(create_app()) as client:
        response = await client.get("/api/v1/local-files/vopa-images/a.png?expires=1&signature=x")

    assert response.status_code == 404


async def test_api_serves_the_built_frontend(monkeypatch, frontend_dist):
    _configure(monkeypatch, FRONTEND_DIST_DIR=str(frontend_dist), LOCAL_PUBLIC_RUNTIME="true")
    from backend.main import create_app

    async with _client(create_app()) as client:
        root = await client.get("/")
        deep_link = await client.get("/documents/123")
        asset = await client.get("/assets/app.js")
        public_file = await client.get("/favicon.svg")
        outside = await client.get("/..%2fsecret.txt")
        unknown_api = await client.get("/api/v1/not-a-route")
        health = await client.get("/health")

    assert root.status_code == 200 and 'id="root"' in root.text
    assert root.headers["cache-control"] == "no-cache"
    assert deep_link.status_code == 200 and 'id="root"' in deep_link.text
    assert asset.text == "console.log('vopa')"
    assert public_file.text == "<svg/>"
    assert "outside the build" not in outside.text
    assert unknown_api.status_code == 404
    assert unknown_api.headers["content-type"].startswith("application/json")
    assert health.json()["status"] == "ok"


async def test_frontend_files_need_no_sign_in_but_the_api_does(monkeypatch, frontend_dist):
    _configure(monkeypatch, FRONTEND_DIST_DIR=str(frontend_dist), LOCAL_PUBLIC_RUNTIME="false")
    from backend.main import create_app

    async with _client(create_app()) as client:
        page = await client.get("/documents")
        api = await client.get("/api/v1/documents")

    assert page.status_code == 200
    assert api.status_code == 401


async def test_without_a_frontend_build_nothing_is_served_outside_the_api(monkeypatch):
    _configure(monkeypatch, LOCAL_PUBLIC_RUNTIME="true")
    from backend.main import create_app

    async with _client(create_app()) as client:
        response = await client.get("/documents")

    assert response.status_code == 404


def test_mounting_a_missing_build_fails_clearly(tmp_path):
    from fastapi import FastAPI

    from backend.frontend_static import mount_frontend

    with pytest.raises(RuntimeError, match="index.html"):
        mount_frontend(FastAPI(), tmp_path)
