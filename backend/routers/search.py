"""Global full-text search endpoint."""

from fastapi import APIRouter, Query

from backend.dependencies import CurrentUser, DB
from backend.services.search import search

router = APIRouter(prefix="/api/v1/search", tags=["search"])


@router.get("")
async def global_search(
    q: str = Query(..., min_length=1, description="Search query"),
    types: str = Query("all", description="Comma-separated: documents,materials,modules or 'all'"),
    user: CurrentUser = ...,
    db: DB = ...,
):
    """Full-text search across documents, materials, and modules.

    Uses PostgreSQL tsvector with ts_rank for relevance.
    Results grouped by type with snippets.
    """
    type_list = None if types == "all" else [t.strip() for t in types.split(",")]
    results = await search(db, q, user.id, types=type_list)
    return results
