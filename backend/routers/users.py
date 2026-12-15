"""User profile, preferences, and GDPR endpoints."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select

from backend.dependencies import DB, CurrentUser, MinIO
from backend.models.audit import AuditLog
from backend.models.job import Job
from backend.schemas.user import (
    UserPreferencesRead,
    UserPreferencesUpdate,
    UserRead,
    UserUpdate,
)
from backend.services.auth import ensure_preferences
from backend.services.gdpr import delete_user_account, export_user_data

router = APIRouter(prefix="/api/v1/users", tags=["users"])


# ---------------------------------------------------------------------------
# GDPR response schemas
# ---------------------------------------------------------------------------


class DataExportJobResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    job_id: uuid.UUID
    status: str
    message: str | None = None


class DataExportStatusResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    job_id: uuid.UUID
    status: str
    download_url: str | None = None
    message: str | None = None


class DeleteConfirmation(BaseModel):
    confirm: bool = False


# ---------------------------------------------------------------------------
# Profile endpoints
# ---------------------------------------------------------------------------


@router.get("/me", response_model=UserRead)
async def get_me(user: CurrentUser):
    return user


@router.put("/me", response_model=UserRead)
async def update_me(body: UserUpdate, user: CurrentUser, db: DB):
    if body.name is not None:
        user.name = body.name
    if body.surname is not None:
        user.surname = body.surname
    if body.company is not None:
        user.company = body.company
    if body.avatar_url is not None:
        user.avatar_url = body.avatar_url
    await db.commit()
    await db.refresh(user)
    return user


# ---------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------


@router.get("/me/preferences", response_model=UserPreferencesRead)
async def get_preferences(user: CurrentUser, db: DB):
    prefs = await ensure_preferences(db, user)
    return prefs


@router.put("/me/preferences", response_model=UserPreferencesRead)
async def update_preferences(body: UserPreferencesUpdate, user: CurrentUser, db: DB):
    prefs = await ensure_preferences(db, user)
    update_data = body.model_dump(exclude_unset=True)
    for key, value in update_data.items():
        setattr(prefs, key, value)
    await db.commit()
    await db.refresh(prefs)
    return prefs


# ---------------------------------------------------------------------------
# GDPR — Data Export
# ---------------------------------------------------------------------------


@router.post(
    "/me/data-export",
    response_model=DataExportJobResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def request_data_export(user: CurrentUser, db: DB, minio: MinIO):
    """GDPR Art.20 — Request a full data export.

    Creates a background job and returns immediately with a job_id.
    Poll GET /me/data-export/{job_id} for the download URL.
    """
    # Check for an existing pending/running export job
    existing = await db.execute(
        select(Job).where(
            Job.user_id == user.id,
            Job.job_type == "gdpr_export",
            Job.status.in_(["queued", "running"]),
        )
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A data export is already in progress.",
        )

    # Create tracking job
    job = Job(
        user_id=user.id,
        job_type="gdpr_export",
        status="running",
        current_step="Collecting user data",
        started_at=datetime.now(UTC),
    )
    db.add(job)
    await db.commit()
    await db.refresh(job)

    # Run export synchronously (data is not huge per user).
    # For very large datasets, this could be offloaded to ARQ.
    try:
        download_url = await export_user_data(user.id, db, minio)
        job.status = "completed"
        job.progress = 1.0
        job.current_step = None
        job.message = download_url
        job.completed_at = datetime.now(UTC)
    except Exception as exc:
        job.status = "failed"
        job.error_message = str(exc)
        job.completed_at = datetime.now(UTC)
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Data export failed.",
        )

    # Audit log
    db.add(
        AuditLog(
            user_id=user.id,
            action="gdpr.data_export",
            resource_type="user",
            resource_id=user.id,
        )
    )
    await db.commit()

    return DataExportJobResponse(
        job_id=job.id,
        status=job.status,
        message="Export ready for download." if job.status == "completed" else None,
    )


@router.get("/me/data-export/{job_id}", response_model=DataExportStatusResponse)
async def get_data_export_status(
    job_id: uuid.UUID,
    user: CurrentUser,
    db: DB,
):
    """Check the status of a data export job."""
    job = await db.get(Job, job_id)
    if job is None or job.user_id != user.id or job.job_type != "gdpr_export":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Export job not found.",
        )

    return DataExportStatusResponse(
        job_id=job.id,
        status=job.status,
        download_url=job.message if job.status == "completed" else None,
        message=job.error_message if job.status == "failed" else job.current_step,
    )


# ---------------------------------------------------------------------------
# GDPR — Account Deletion
# ---------------------------------------------------------------------------


@router.delete("/me", status_code=status.HTTP_202_ACCEPTED)
async def delete_me(body: DeleteConfirmation, user: CurrentUser, db: DB):
    """GDPR Art.17 — Request account deletion (soft delete).

    Requires `{"confirm": true}` in the request body.
    The account enters a 30-day grace period before permanent deletion.
    """
    if not body.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You must set confirm=true to delete your account.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Account is already scheduled for deletion.",
        )

    await delete_user_account(user.id, db)

    return {
        "detail": "Account scheduled for deletion. You have 30 days to request restoration.",
    }
