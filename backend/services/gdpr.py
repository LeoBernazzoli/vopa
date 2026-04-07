"""GDPR compliance service — data export, soft delete, hard delete."""

import io
import json
import logging
import uuid
import zipfile
from datetime import datetime, timedelta, timezone

import httpx
from miniopy_async import Minio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from backend.config import get_settings
from backend.models.audit import AuditLog
from backend.models.chat import ChatSession
from backend.models.document import Document
from backend.models.document_image_asset import DocumentImageAsset
from backend.models.export import Export
from backend.models.image import AIImage
from backend.models.material import Material, MaterialModule
from backend.models.project import Project
from backend.models.user import User, UserPreferences

logger = logging.getLogger(__name__)

GRACE_PERIOD_DAYS = 30
EXPORT_PRESIGNED_EXPIRY = timedelta(hours=24)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _json_serial(obj: object) -> str:
    """JSON serializer for objects not serializable by default."""
    if isinstance(obj, (datetime,)):
        return obj.isoformat()
    if isinstance(obj, uuid.UUID):
        return str(obj)
    raise TypeError(f"Type {type(obj)} not serializable")


def _to_dict(row: object, exclude: set[str] | None = None) -> dict:
    """Convert a SQLAlchemy model instance to a plain dict."""
    exclude = exclude or set()
    data = {}
    for col in row.__table__.columns:
        if col.name in exclude:
            continue
        val = getattr(row, col.name if col.name != "metadata" else "metadata_", None)
        data[col.name] = val
    return data


def _dump_json(obj: object) -> bytes:
    return json.dumps(obj, default=_json_serial, ensure_ascii=False, indent=2).encode("utf-8")


# ---------------------------------------------------------------------------
# Data export
# ---------------------------------------------------------------------------

async def export_user_data(
    user_id: uuid.UUID,
    db: AsyncSession,
    minio: Minio,
) -> str:
    """Collect all user data into a ZIP and upload to MinIO.

    Returns a presigned download URL (24h expiry).
    """
    settings = get_settings()
    buf = io.BytesIO()

    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        # -- User profile --
        user = await db.get(User, user_id)
        if user is None:
            raise ValueError(f"User {user_id} not found")
        zf.writestr("profile.json", _dump_json(_to_dict(user)))

        # -- Preferences --
        prefs_result = await db.execute(
            select(UserPreferences).where(UserPreferences.user_id == user_id)
        )
        prefs = prefs_result.scalar_one_or_none()
        if prefs:
            zf.writestr("preferences.json", _dump_json(_to_dict(prefs)))

        # -- Documents (metadata + files from MinIO) --
        docs_result = await db.execute(
            select(Document).where(Document.user_id == user_id)
        )
        documents = docs_result.scalars().all()
        for doc in documents:
            prefix = f"documents/{doc.id}"
            zf.writestr(f"{prefix}/metadata.json", _dump_json(_to_dict(doc)))
            # Download original file from MinIO
            try:
                response = await minio.get_object(
                    settings.minio_documents_bucket, doc.minio_path
                )
                file_data = await response.read()
                await response.close()
                await response.release()
                zf.writestr(f"{prefix}/{doc.original_filename}", file_data)
            except Exception:
                logger.warning(
                    "Could not download file for doc %s: %s", doc.id, doc.minio_path
                )

        # -- Projects --
        projects_result = await db.execute(
            select(Project).where(Project.user_id == user_id)
        )
        projects = projects_result.scalars().all()
        for proj in projects:
            zf.writestr(f"projects/{proj.id}.json", _dump_json(_to_dict(proj)))

        # -- Materials + modules + versions --
        materials_result = await db.execute(
            select(Material)
            .where(Material.user_id == user_id)
            .options(
                selectinload(Material.modules).selectinload(MaterialModule.versions)
            )
        )
        materials = materials_result.scalars().all()
        for mat in materials:
            prefix = f"materials/{mat.id}"
            zf.writestr(f"{prefix}/metadata.json", _dump_json(_to_dict(mat)))
            for module in mat.modules:
                mod_data = _to_dict(module)
                mod_data["versions"] = [_to_dict(v) for v in module.versions]
                zf.writestr(f"{prefix}/modules/{module.id}.json", _dump_json(mod_data))

        # -- Chat sessions + messages --
        sessions_result = await db.execute(
            select(ChatSession)
            .where(ChatSession.user_id == user_id)
            .options(selectinload(ChatSession.messages))
        )
        sessions = sessions_result.scalars().all()
        for session in sessions:
            session_data = _to_dict(session)
            session_data["messages"] = [_to_dict(msg) for msg in session.messages]
            zf.writestr(f"chat_sessions/{session.id}.json", _dump_json(session_data))

        # -- Exports --
        exports_result = await db.execute(
            select(Export).where(Export.user_id == user_id)
        )
        exports = exports_result.scalars().all()
        if exports:
            zf.writestr(
                "exports/metadata.json",
                _dump_json([_to_dict(e) for e in exports]),
            )

        # -- AI Images --
        images_result = await db.execute(
            select(AIImage).where(AIImage.user_id == user_id)
        )
        images = images_result.scalars().all()
        if images:
            zf.writestr(
                "images/metadata.json",
                _dump_json([_to_dict(img) for img in images]),
            )

        # -- Document Image Assets (V15.3) --
        doc_images_result = await db.execute(
            select(DocumentImageAsset).where(DocumentImageAsset.user_id == user_id)
        )
        doc_images = doc_images_result.scalars().all()
        if doc_images:
            zf.writestr(
                "document_images/metadata.json",
                _dump_json([_to_dict(img) for img in doc_images]),
            )

        # -- Audit logs --
        audit_result = await db.execute(
            select(AuditLog)
            .where(AuditLog.user_id == user_id)
            .order_by(AuditLog.created_at)
        )
        audit_logs = audit_result.scalars().all()
        if audit_logs:
            zf.writestr(
                "audit_logs/logs.json",
                _dump_json([_to_dict(log) for log in audit_logs]),
            )

    # Upload ZIP to MinIO
    zip_bytes = buf.getvalue()
    storage_path = f"gdpr-exports/{user_id}/{uuid.uuid4()}.zip"

    await minio.put_object(
        bucket_name=settings.minio_exports_bucket,
        object_name=storage_path,
        data=io.BytesIO(zip_bytes),
        length=len(zip_bytes),
        content_type="application/zip",
    )

    # Generate presigned URL
    url = await minio.presigned_get_object(
        bucket_name=settings.minio_exports_bucket,
        object_name=storage_path,
        expires=EXPORT_PRESIGNED_EXPIRY,
    )
    logger.info("GDPR data export for user %s uploaded (%d bytes)", user_id, len(zip_bytes))
    return url


# ---------------------------------------------------------------------------
# Soft delete (30-day grace period)
# ---------------------------------------------------------------------------

async def delete_user_account(
    user_id: uuid.UUID,
    db: AsyncSession,
) -> None:
    """Soft-delete: anonymise PII, mark inactive, set deletion timer.

    The user has 30 days to request account restoration before hard delete.
    """
    user = await db.get(User, user_id)
    if user is None:
        raise ValueError(f"User {user_id} not found")

    user.is_active = False
    user.deleted_at = datetime.now(timezone.utc)
    user.email = f"deleted-{user.id}@deleted.local"
    user.name = None
    user.surname = None
    user.company = None
    user.avatar_url = None

    # Audit log (anonymized reference)
    db.add(AuditLog(
        user_id=user_id,
        action="gdpr.account_soft_delete",
        resource_type="user",
        resource_id=user_id,
        details={"note": "User requested account deletion. 30-day grace period started."},
    ))

    await db.commit()
    logger.info("Soft-deleted user %s", user_id)


# ---------------------------------------------------------------------------
# Hard delete (permanent)
# ---------------------------------------------------------------------------

async def hard_delete_user(
    user_id: uuid.UUID,
    db: AsyncSession,
    minio: Minio,
) -> None:
    """Permanently delete all user data from PostgreSQL, MinIO, FalkorDB, and Zitadel."""
    settings = get_settings()

    user = await db.get(User, user_id)
    if user is None:
        logger.warning("hard_delete_user called for non-existent user %s", user_id)
        return

    zitadel_user_id = user.zitadel_user_id

    # -- 1. Delete MinIO files: documents --
    docs_result = await db.execute(
        select(Document).where(Document.user_id == user_id)
    )
    documents = docs_result.scalars().all()
    falkordb_graph_ids: list[str] = []
    for doc in documents:
        if doc.falkordb_graph_id:
            falkordb_graph_ids.append(doc.falkordb_graph_id)
        try:
            await minio.remove_object(settings.minio_documents_bucket, doc.minio_path)
        except Exception:
            logger.warning("Failed to delete MinIO doc %s", doc.minio_path)

    # -- 2. Delete MinIO files: images --
    images_result = await db.execute(
        select(AIImage).where(AIImage.user_id == user_id)
    )
    images = images_result.scalars().all()
    for img in images:
        try:
            await minio.remove_object(settings.minio_images_bucket, img.minio_path)
        except Exception:
            logger.warning("Failed to delete MinIO image %s", img.minio_path)

    # -- 2b. Delete MinIO files: extracted document image assets --
    doc_images_result = await db.execute(
        select(DocumentImageAsset).where(DocumentImageAsset.user_id == user_id)
    )
    doc_images = doc_images_result.scalars().all()
    for img in doc_images:
        if img.minio_path:
            try:
                await minio.remove_object(settings.minio_images_bucket, img.minio_path)
            except Exception:
                logger.warning("Failed to delete MinIO document image %s", img.minio_path)

    # -- 3. Delete MinIO files: exports --
    exports_result = await db.execute(
        select(Export).where(Export.user_id == user_id)
    )
    exports = exports_result.scalars().all()
    for exp in exports:
        if exp.minio_path:
            try:
                await minio.remove_object(settings.minio_documents_bucket, exp.minio_path)
            except Exception:
                logger.warning("Failed to delete MinIO export %s", exp.minio_path)

    # -- 4. Delete MinIO GDPR exports --
    try:
        gdpr_prefix = f"gdpr-exports/{user_id}/"
        objects = minio.list_objects(settings.minio_exports_bucket, prefix=gdpr_prefix, recursive=True)
        async for obj in objects:
            await minio.remove_object(settings.minio_exports_bucket, obj.object_name)
    except Exception:
        logger.warning("Failed to clean up GDPR exports for user %s", user_id)

    # -- 5. Delete FalkorDB graphs --
    if falkordb_graph_ids:
        try:
            await _delete_falkordb_graphs(settings, falkordb_graph_ids)
        except Exception:
            logger.warning("Failed to delete FalkorDB graphs for user %s", user_id)

    # -- 6. Delete all PostgreSQL records (cascade from user) --
    # Nullify audit log user_id references first (ON DELETE SET NULL)
    await db.execute(
        AuditLog.__table__.update()
        .where(AuditLog.user_id == user_id)
        .values(user_id=None)
    )

    # Final audit log entry (anonymized — no user_id)
    db.add(AuditLog(
        user_id=None,
        action="gdpr.account_hard_delete",
        resource_type="user",
        details={
            "note": "User permanently deleted (GDPR). All data removed.",
            "anonymized_ref": str(user_id),
        },
    ))

    # Delete user — CASCADE will clean up documents, projects, materials, etc.
    await db.delete(user)
    await db.commit()

    # -- 7. Remove from Zitadel --
    await _delete_zitadel_user(settings, zitadel_user_id)

    logger.info("Hard-deleted user %s (Zitadel: %s)", user_id, zitadel_user_id)


async def _delete_falkordb_graphs(settings, graph_ids: list[str]) -> None:
    """Delete FalkorDB graphs by issuing GRAPH.DELETE commands via Redis protocol."""
    import redis.asyncio as aioredis

    r = aioredis.Redis(
        host=settings.falkordb_host,
        port=settings.falkordb_port,
        decode_responses=True,
    )
    try:
        for graph_id in graph_ids:
            try:
                await r.execute_command("GRAPH.DELETE", graph_id)
                logger.info("Deleted FalkorDB graph %s", graph_id)
            except Exception:
                logger.warning("Failed to delete FalkorDB graph %s", graph_id)
    finally:
        await r.aclose()


async def _delete_zitadel_user(settings, zitadel_user_id: str) -> None:
    """Delete a user from Zitadel via the management API."""
    if not settings.zitadel_management_api_url or not settings.zitadel_service_user_token:
        logger.warning(
            "Zitadel management API not configured — skipping user deletion for %s",
            zitadel_user_id,
        )
        return

    url = f"{settings.zitadel_management_api_url.rstrip('/')}/users/{zitadel_user_id}"
    async with httpx.AsyncClient() as client:
        resp = await client.delete(
            url,
            headers={"Authorization": f"Bearer {settings.zitadel_service_user_token}"},
            timeout=15,
        )
        if resp.status_code in (200, 204, 404):
            logger.info("Zitadel user %s deleted (status=%d)", zitadel_user_id, resp.status_code)
        else:
            logger.error(
                "Failed to delete Zitadel user %s: %d %s",
                zitadel_user_id, resp.status_code, resp.text,
            )


# ---------------------------------------------------------------------------
# Scheduled: check pending deletions
# ---------------------------------------------------------------------------

async def check_pending_deletions(
    db: AsyncSession,
    minio: Minio,
) -> int:
    """Find users past the 30-day grace period and hard-delete them.

    Returns the number of users deleted.
    """
    cutoff = datetime.now(timezone.utc) - timedelta(days=GRACE_PERIOD_DAYS)

    result = await db.execute(
        select(User).where(
            User.is_active.is_(False),
            User.deleted_at.isnot(None),
            User.deleted_at <= cutoff,
        )
    )
    users = result.scalars().all()

    deleted_count = 0
    for user in users:
        try:
            await hard_delete_user(user.id, db, minio)
            deleted_count += 1
        except Exception:
            logger.exception("Failed to hard-delete user %s", user.id)

    if deleted_count:
        logger.info("GDPR scheduled cleanup: hard-deleted %d users", deleted_count)
    return deleted_count
