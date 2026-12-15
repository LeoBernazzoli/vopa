"""Presigned document URLs: signed for the address browsers use, and text as UTF-8.

A small fake S3 server answers the one request presigning makes, the bucket's
region, so the tests also show that requests go to MINIO_ENDPOINT while the
URLs name MINIO_PUBLIC_URL, a host that does not resolve here.
"""

import io
from urllib.parse import parse_qs, urlsplit

import pytest
from aiohttp import web

from backend.config import Settings
from backend.services.local_object_store import LocalObjectStore
from backend.services.storage import create_object_store, get_document_url

_LOCATION = (
    '<?xml version="1.0" encoding="UTF-8"?>'
    '<LocationConstraint xmlns="http://s3.amazonaws.com/doc/2006-03-01/">'
    "us-east-1</LocationConstraint>"
)


async def _bucket_location(request: web.Request) -> web.Response:
    assert "location" in request.query
    return web.Response(text=_LOCATION, content_type="application/xml")


@pytest.fixture
async def s3_endpoint():
    """host:port of a server that answers GetBucketLocation."""
    app = web.Application()
    app.router.add_get("/{bucket}", _bucket_location)
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    host, port = runner.addresses[0][:2]
    yield f"{host}:{port}"
    await runner.cleanup()


def _client(endpoint: str, public_url: str = ""):
    return create_object_store(
        Settings(_env_file=None, minio_endpoint=endpoint, minio_public_url=public_url)
    )


async def test_presigned_urls_name_the_public_address(s3_endpoint):
    client = _client(s3_endpoint, public_url="http://storage.vopa.test:9000")
    try:
        url = await get_document_url(client, "u1/documents/d1/procedura.md")
    finally:
        await client.close_session()

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}" == "http://storage.vopa.test:9000"
    assert parts.path == "/vopa-documents/u1/documents/d1/procedura.md"
    query = parse_qs(parts.query)
    # The signature covers the host, so it holds for the address in the URL.
    assert query["X-Amz-SignedHeaders"] == ["host"]
    assert "/us-east-1/s3/aws4_request" in query["X-Amz-Credential"][0]


async def test_without_a_public_address_urls_name_the_endpoint(s3_endpoint):
    client = _client(s3_endpoint)
    try:
        url = await get_document_url(client, "u1/documents/d1/procedura.md")
    finally:
        await client.close_session()

    assert url.startswith(f"http://{s3_endpoint}/vopa-documents/u1/documents/d1/procedura.md?")


async def test_markdown_and_text_links_declare_utf8(s3_endpoint):
    client = _client(s3_endpoint, public_url="http://storage.vopa.test:9000")
    try:
        markdown = await get_document_url(client, "u1/documents/d1/procedura.md")
        text = await get_document_url(client, "u1/documents/d2/NOTE.TXT")
        pdf = await get_document_url(client, "u1/documents/d3/manuale.pdf")
        html = await get_document_url(client, "u1/documents/d4/pagina.html")
    finally:
        await client.close_session()

    assert parse_qs(urlsplit(markdown).query)["response-content-type"] == [
        "text/markdown; charset=utf-8"
    ]
    assert parse_qs(urlsplit(text).query)["response-content-type"] == ["text/plain; charset=utf-8"]
    # PDFs need no charset; HTML can declare its own, which a header would override.
    assert "response-content-type" not in parse_qs(urlsplit(pdf).query)
    assert "response-content-type" not in parse_qs(urlsplit(html).query)


async def test_the_local_store_serves_markdown_as_utf8(tmp_path):
    store = LocalObjectStore(tmp_path, public_url="http://127.0.0.1:8765", signing_key="k")
    await store.make_bucket("vopa-documents")
    body = "Qualità e responsabilità".encode()
    await store.put_object("vopa-documents", "u1/procedura.md", io.BytesIO(body), len(body))

    url = urlsplit(await get_document_url(store, "u1/procedura.md"))
    bucket, name = url.path.removeprefix("/api/v1/local-files/").split("/", 1)
    _, headers = store.resolve_presigned(
        bucket, name, {key: value[0] for key, value in parse_qs(url.query).items()}
    )

    assert headers["Content-Type"] == "text/markdown; charset=utf-8"
