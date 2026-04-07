"""Shared resolver for canonical beat visual assets."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from miniopy_async import Minio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.document_image_asset import DocumentImageAsset
from backend.services.storage import get_image_url


@dataclass(slots=True)
class ResolvedVisualAsset:
    document_image_asset_id: str
    image_id: str | None
    source_document_id: str
    page: int | None
    caption: str | None
    alt_text: str | None
    source_heading: str | None
    mime_type: str
    width: int | None
    height: int | None
    minio_path: str
    presigned_url: str | None = None
    bytes_data: bytes | None = None


class InMemoryVisualAssetResolver:
    """Sync resolver wrapper for exporters."""

    def __init__(self, resolved_assets: dict[str, ResolvedVisualAsset]) -> None:
        self._resolved_assets = dict(resolved_assets or {})

    def resolve(self, ref_or_id: Any) -> ResolvedVisualAsset:
        document_image_asset_id = _document_image_asset_id(ref_or_id)
        try:
            return self._resolved_assets[document_image_asset_id]
        except KeyError as exc:
            raise KeyError(f"Visual asset not preloaded: {document_image_asset_id}") from exc


async def resolve_visual_asset_ref(
    db: AsyncSession,
    minio: Minio,
    ref_or_id: Any,
    *,
    include_bytes: bool = False,
    include_presigned_url: bool = False,
) -> ResolvedVisualAsset:
    resolved = await resolve_visual_asset_refs(
        db,
        minio,
        [ref_or_id],
        include_bytes=include_bytes,
        include_presigned_url=include_presigned_url,
    )
    document_image_asset_id = _document_image_asset_id(ref_or_id)
    try:
        return resolved[document_image_asset_id]
    except KeyError as exc:
        raise ValueError(f"Visual asset not found: {document_image_asset_id}") from exc


async def resolve_visual_asset_refs(
    db: AsyncSession,
    minio: Minio,
    refs_or_ids: list[Any],
    *,
    include_bytes: bool = False,
    include_presigned_url: bool = False,
) -> dict[str, ResolvedVisualAsset]:
    document_image_asset_ids = [
        _document_image_asset_id(item)
        for item in refs_or_ids
        if _document_image_asset_id(item)
    ]
    if not document_image_asset_ids:
        return {}

    unique_ids = []
    seen: set[str] = set()
    for asset_id in document_image_asset_ids:
        if asset_id in seen:
            continue
        seen.add(asset_id)
        unique_ids.append(asset_id)

    stmt = select(DocumentImageAsset).where(
        DocumentImageAsset.id.in_([uuid.UUID(item) for item in unique_ids])
    )
    result = await db.execute(stmt)
    records = {
        str(record.id): record
        for record in result.scalars().all()
    }

    resolved: dict[str, ResolvedVisualAsset] = {}
    for item in refs_or_ids:
        asset_id = _document_image_asset_id(item)
        if not asset_id:
            continue
        record = records.get(asset_id)
        if record is None:
            continue
        resolved[asset_id] = await _resolve_record(
            minio=minio,
            record=record,
            ref=item,
            include_bytes=include_bytes,
            include_presigned_url=include_presigned_url,
        )
    return resolved


async def _resolve_record(
    *,
    minio: Minio,
    record: DocumentImageAsset,
    ref: Any,
    include_bytes: bool,
    include_presigned_url: bool,
) -> ResolvedVisualAsset:
    settings = get_settings()
    presigned_url = None
    if include_presigned_url:
        presigned_url = await get_image_url(minio, record.minio_path)

    bytes_data = None
    if include_bytes:
        response = await minio.get_object(
            settings.minio_images_bucket,
            record.minio_path,
        )
        try:
            bytes_data = await response.read()
        finally:
            close = getattr(response, "close", None)
            if callable(close):
                close()
            release = getattr(response, "release_conn", None)
            if callable(release):
                release()

    caption = _clean_optional_text(
        getattr(ref, "caption", None)
        or record.heading
        or record.description_short
    )
    alt_text = _clean_optional_text(
        getattr(ref, "alt_text", None)
        or record.description_short
        or record.heading
        or f"Immagine documento pagina {record.page}"
    )

    return ResolvedVisualAsset(
        document_image_asset_id=str(record.id),
        image_id=record.image_id,
        source_document_id=str(record.document_id),
        page=record.page,
        caption=caption,
        alt_text=alt_text,
        source_heading=_clean_optional_text(getattr(ref, "source_heading", None) or record.heading),
        mime_type=record.mime_type,
        width=record.width,
        height=record.height,
        minio_path=record.minio_path,
        presigned_url=presigned_url,
        bytes_data=bytes_data,
    )


def _document_image_asset_id(ref_or_id: Any) -> str:
    if ref_or_id is None:
        return ""
    if isinstance(ref_or_id, str):
        return ref_or_id
    if isinstance(ref_or_id, uuid.UUID):
        return str(ref_or_id)
    return str(getattr(ref_or_id, "document_image_asset_id", "") or "").strip()


def _clean_optional_text(value: Any) -> str | None:
    text = str(value or "").strip()
    return text or None
