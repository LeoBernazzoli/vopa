"""Object storage operations for documents and images.

The client is a MinIO client for any S3-compatible server, or a
``LocalObjectStore`` (a folder on disk) when STORAGE_BACKEND=local. Both answer
the same calls, so nothing below depends on which one runs.
"""

import io
import uuid
from datetime import timedelta
from pathlib import Path

from miniopy_async import Minio

from backend.config import Settings, get_settings
from backend.services.local_object_store import LocalObjectStore

PRESIGNED_URL_EXPIRY = timedelta(hours=1)

# Markdown and plain text cannot declare their encoding, and without a charset in
# the response browsers read them as Windows-1252, which garbles accented text.
# Ingestion reads these uploads as UTF-8, so the preview does too. HTML is left
# out: it can declare its own charset, and a header would override it.
_UTF8_TEXT_TYPES = {".md": "text/markdown", ".markdown": "text/markdown", ".txt": "text/plain"}

ObjectStore = Minio | LocalObjectStore


def create_object_store(settings: Settings) -> ObjectStore:
    """The object storage client the settings ask for."""
    if settings.storage_backend == "local":
        if not settings.local_storage_dir:
            raise ValueError("STORAGE_BACKEND=local needs LOCAL_STORAGE_DIR")
        return LocalObjectStore(
            Path(settings.local_storage_dir),
            public_url=settings.local_storage_public_url,
            signing_key=settings.local_storage_signing_key,
        )
    return Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=settings.minio_secure,
        # Requests go to the endpoint; presigned URLs are built and signed for
        # the address the browser uses.
        server_url=settings.minio_public_url or None,
    )


async def ensure_buckets(client: ObjectStore) -> None:
    """Create required buckets if they don't exist."""
    settings = get_settings()
    for bucket in (
        settings.minio_documents_bucket,
        settings.minio_images_bucket,
        settings.minio_exports_bucket,
        settings.minio_knowledge_bucket,
    ):
        if not await client.bucket_exists(bucket):
            await client.make_bucket(bucket)


async def upload_document(
    client: ObjectStore,
    file_data: bytes,
    filename: str,
    content_type: str,
    user_id: uuid.UUID,
) -> str:
    """Upload a document. Returns the storage path."""
    settings = get_settings()
    storage_path = f"{user_id}/documents/{uuid.uuid4()}/{filename}"

    await client.put_object(
        bucket_name=settings.minio_documents_bucket,
        object_name=storage_path,
        data=io.BytesIO(file_data),
        length=len(file_data),
        content_type=content_type,
    )
    return storage_path


async def get_document_url(client: ObjectStore, storage_path: str) -> str:
    """Generate a presigned URL for document download (1h expiry)."""
    settings = get_settings()
    text_type = _UTF8_TEXT_TYPES.get(Path(storage_path).suffix.lower())
    return await client.presigned_get_object(
        bucket_name=settings.minio_documents_bucket,
        object_name=storage_path,
        expires=PRESIGNED_URL_EXPIRY,
        response_headers=(
            {"response-content-type": f"{text_type}; charset=utf-8"} if text_type else None
        ),
    )


async def upload_image(
    client: ObjectStore,
    file_data: bytes,
    filename: str,
    content_type: str,
    user_id: uuid.UUID,
) -> str:
    """Upload an image. Returns the storage path."""
    settings = get_settings()
    storage_path = f"{user_id}/images/{uuid.uuid4()}/{filename}"

    await client.put_object(
        bucket_name=settings.minio_images_bucket,
        object_name=storage_path,
        data=io.BytesIO(file_data),
        length=len(file_data),
        content_type=content_type,
    )
    return storage_path


async def upload_document_image(
    client: ObjectStore,
    file_data: bytes,
    *,
    user_id: uuid.UUID,
    document_id: uuid.UUID,
    page: int,
    image_id: str,
    content_type: str = "image/png",
    ext: str = "png",
) -> str:
    """Upload an ingestion-time document image with deterministic pathing."""
    settings = get_settings()
    safe_ext = (ext or "png").strip(".").lower()
    storage_path = f"{user_id}/documents/{document_id}/images/{page}/{image_id}.{safe_ext}"
    await client.put_object(
        bucket_name=settings.minio_images_bucket,
        object_name=storage_path,
        data=io.BytesIO(file_data),
        length=len(file_data),
        content_type=content_type,
    )
    return storage_path


async def get_image_url(client: ObjectStore, storage_path: str) -> str:
    """Generate a presigned URL for image access (1h expiry)."""
    settings = get_settings()
    return await client.presigned_get_object(
        bucket_name=settings.minio_images_bucket,
        object_name=storage_path,
        expires=PRESIGNED_URL_EXPIRY,
    )


async def delete_file(client: ObjectStore, bucket: str, storage_path: str) -> None:
    """Delete a file from a bucket."""
    await client.remove_object(bucket_name=bucket, object_name=storage_path)
