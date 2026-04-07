"""Local public runtime bootstrap endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from backend.config import get_settings
from backend.dependencies import DB
from backend.services.dev_bootstrap import ensure_local_public_runtime_context

router = APIRouter(prefix="/api/v1/dev", tags=["dev"])


def _serialize_context(context: dict[str, object]) -> dict[str, object]:
    user = context["user"]
    project = context["project"]
    configuration_session = context["configuration_session"]
    return {
        "local_public_runtime": True,
        "user": {
            "id": str(user.id),
            "email": user.email,
            "name": user.name,
            "surname": user.surname,
            "org_id": user.zitadel_org_id,
        },
        "project": {
            "id": str(project.id),
            "title": project.title,
            "description": project.description,
        },
        "configuration_session": {
            "id": str(configuration_session.id),
            "project_id": str(configuration_session.project_id),
            "session_type": configuration_session.session_type,
            "title": configuration_session.title,
            "config_status": configuration_session.config_status,
        },
    }


@router.get("/bootstrap")
async def bootstrap_local_public_runtime(db: DB):
    settings = get_settings()
    if not settings.local_public_runtime:
        raise HTTPException(status_code=404, detail="Not found")

    context = await ensure_local_public_runtime_context(db, settings)
    return _serialize_context(context)
