"""MinIO storage operations for documents and images."""

import io
import uuid
from datetime import timedelta

from miniopy_async import Minio

from backend.config import get_settings

PRESIGNED_URL_EXPIRY = timedelta(hours=1)


async def ensure_buckets(client: Minio) -> None:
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
    client: Minio,
    file_data: bytes,
    filename: str,
    content_type: str,
    user_id: uuid.UUID,
) -> str:
    """Upload a document to MinIO. Returns the storage path."""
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


async def get_document_url(client: Minio, storage_path: str) -> str:
    """Generate a presigned URL for document download (1h expiry)."""
    settings = get_settings()
    return await client.presigned_get_object(
        bucket_name=settings.minio_documents_bucket,
        object_name=storage_path,
        expires=PRESIGNED_URL_EXPIRY,
    )


async def upload_image(
    client: Minio,
    file_data: bytes,
    filename: str,
    content_type: str,
    user_id: uuid.UUID,
) -> str:
    """Upload an image to MinIO. Returns the storage path."""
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
    client: Minio,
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
    storage_path = (
        f"{user_id}/documents/{document_id}/images/{page}/{image_id}.{safe_ext}"
    )
    await client.put_object(
        bucket_name=settings.minio_images_bucket,
        object_name=storage_path,
        data=io.BytesIO(file_data),
        length=len(file_data),
        content_type=content_type,
    )
    return storage_path


async def get_image_url(client: Minio, storage_path: str) -> str:
    """Generate a presigned URL for image access (1h expiry)."""
    settings = get_settings()
    return await client.presigned_get_object(
        bucket_name=settings.minio_images_bucket,
        object_name=storage_path,
        expires=PRESIGNED_URL_EXPIRY,
    )


async def delete_file(client: Minio, bucket: str, storage_path: str) -> None:
    """Delete a file from a MinIO bucket."""
    await client.remove_object(bucket_name=bucket, object_name=storage_path)
