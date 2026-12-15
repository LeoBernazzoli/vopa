"""LocalObjectStore: the folder that stands in for MinIO in the local runtime."""

import io
import time
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from backend.services.local_object_store import (
    LOCAL_FILES_ROUTE,
    LocalObjectStore,
    guess_content_type,
)


@pytest.fixture
def store(tmp_path):
    return LocalObjectStore(
        tmp_path / "storage", public_url="http://127.0.0.1:8765/", signing_key="test-key"
    )


async def _put(store, bucket, name, data=b"hello"):
    await store.make_bucket(bucket)
    return await store.put_object(bucket, name, io.BytesIO(data), len(data))


def _query(url):
    return {key: values[0] for key, values in parse_qs(urlsplit(url).query).items()}


async def test_put_and_get_round_trip(store):
    result = await _put(store, "vopa-documents", "u1/documents/d1/manual.pdf", b"%PDF-1.7")

    response = await store.get_object("vopa-documents", "u1/documents/d1/manual.pdf")

    assert await response.read() == b"%PDF-1.7"
    assert response.headers["Content-Type"] == "application/pdf"
    assert result.object_name == "u1/documents/d1/manual.pdf"
    assert (store.root / "vopa-documents" / "u1" / "documents" / "d1" / "manual.pdf").is_file()


async def test_get_object_reads_a_byte_range(store):
    await _put(store, "vopa-images", "a/b.bin", b"0123456789")

    response = await store.get_object("vopa-images", "a/b.bin", offset=2, length=3)

    assert await response.read() == b"234"


async def test_close_and_release_work_awaited_or_not(store):
    await _put(store, "vopa-images", "a/b.png")
    response = await store.get_object("vopa-images", "a/b.png")

    response.close()
    response.release()
    response.release_conn()
    await response.close()
    await response.release()


async def test_get_missing_object_raises(store):
    await store.make_bucket("vopa-documents")

    with pytest.raises(FileNotFoundError):
        await store.get_object("vopa-documents", "nope.pdf")


async def test_buckets(store):
    assert not await store.bucket_exists("vopa-exports")

    await store.make_bucket("vopa-exports")
    await store.make_bucket("vopa-exports")  # creating it twice is harmless

    assert await store.bucket_exists("vopa-exports")


async def test_remove_object_is_idempotent_and_prunes_empty_folders(store):
    await _put(store, "vopa-exports", "gdpr-exports/u1/export.zip")

    await store.remove_object("vopa-exports", "gdpr-exports/u1/export.zip")
    await store.remove_object("vopa-exports", "gdpr-exports/u1/export.zip")

    assert list((store.root / "vopa-exports").iterdir()) == []


async def test_list_objects(store):
    for name in ("gdpr-exports/u1/a.zip", "gdpr-exports/u1/b.zip", "gdpr-exports/u2/c.zip"):
        await _put(store, "vopa-exports", name)

    recursive = [
        o.object_name
        async for o in store.list_objects("vopa-exports", "gdpr-exports/u1/", recursive=True)
    ]
    top_level = [o.object_name async for o in store.list_objects("vopa-exports", "gdpr-exports/")]

    assert recursive == ["gdpr-exports/u1/a.zip", "gdpr-exports/u1/b.zip"]
    assert top_level == ["gdpr-exports/u1/", "gdpr-exports/u2/"]


async def test_list_objects_of_a_missing_bucket_is_empty(store):
    assert [o async for o in store.list_objects("vopa-exports", recursive=True)] == []


@pytest.mark.parametrize(
    "name", ["", "/abs/path", "a/../b", "../escape", "a//b", "a/./b", "a\\b", "a\x00b"]
)
def test_object_names_cannot_leave_the_bucket(store, name):
    with pytest.raises(ValueError):
        store.object_path("vopa-documents", name)


@pytest.mark.parametrize("bucket", ["", "..", "Vopa", "a", "vopa/documents"])
def test_invalid_bucket_names_are_rejected(store, bucket):
    with pytest.raises(ValueError):
        store.object_path(bucket, "file.txt")


def test_a_signing_key_is_required(tmp_path):
    with pytest.raises(ValueError):
        LocalObjectStore(tmp_path, public_url="http://127.0.0.1:8765", signing_key="")


async def test_presigned_url_points_at_the_local_files_route(store):
    url = await store.presigned_get_object("vopa-documents", "u1/documents/d1/my file.pdf")

    parts = urlsplit(url)
    assert f"{parts.scheme}://{parts.netloc}" == "http://127.0.0.1:8765"
    assert parts.path == f"{LOCAL_FILES_ROUTE}/vopa-documents/u1/documents/d1/my%20file.pdf"
    assert set(_query(url)) == {"expires", "signature"}


async def test_presigned_url_resolves_to_the_file(store):
    await _put(store, "vopa-exports", "m1/course.zip", b"PK")
    url = await store.presigned_get_object(
        "vopa-exports",
        "m1/course.zip",
        expires=timedelta(hours=24),
        response_headers={"response-content-disposition": 'attachment; filename="course.zip"'},
    )

    path, headers = store.resolve_presigned("vopa-exports", "m1/course.zip", _query(url))

    assert path.read_bytes() == b"PK"
    assert headers == {
        "Content-Type": "application/zip",
        "Content-Disposition": 'attachment; filename="course.zip"',
    }


async def test_tampered_or_expired_urls_are_refused(store):
    await _put(store, "vopa-exports", "m1/course.zip")
    query = _query(await store.presigned_get_object("vopa-exports", "m1/course.zip"))

    with pytest.raises(PermissionError):
        store.resolve_presigned("vopa-exports", "m1/other.zip", query)
    with pytest.raises(PermissionError):
        store.resolve_presigned("vopa-exports", "m1/course.zip", {**query, "signature": "0" * 64})
    with pytest.raises(PermissionError):
        store.resolve_presigned(
            "vopa-exports",
            "m1/course.zip",
            {**query, "response-content-disposition": "inline"},
        )

    expired = _query(
        await store.presigned_get_object("vopa-exports", "m1/course.zip", expires=timedelta(0))
    )
    time.sleep(1.1)
    with pytest.raises(PermissionError):
        store.resolve_presigned("vopa-exports", "m1/course.zip", expired)


async def test_a_url_signed_with_another_key_is_refused(store, tmp_path):
    await _put(store, "vopa-exports", "m1/course.zip")
    other = LocalObjectStore(store.root, public_url=store.public_url, signing_key="other-key")
    query = _query(await other.presigned_get_object("vopa-exports", "m1/course.zip"))

    with pytest.raises(PermissionError):
        store.resolve_presigned("vopa-exports", "m1/course.zip", query)


async def test_presigned_url_of_a_missing_file(store):
    await store.make_bucket("vopa-exports")
    query = _query(await store.presigned_get_object("vopa-exports", "m1/gone.zip"))

    with pytest.raises(FileNotFoundError):
        store.resolve_presigned("vopa-exports", "m1/gone.zip", query)


def test_content_type_comes_from_the_extension():
    assert guess_content_type("a/b/slides.pptx") == (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation"
    )
    assert guess_content_type("a/b/image.png") == "image/png"
    assert guess_content_type("a/b/no-extension") == "application/octet-stream"
