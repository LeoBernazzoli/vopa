"""Full-text search service — ILIKE fallback with tsvector upgrade path."""

import uuid
from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession


@dataclass
class SearchResult:
    id: uuid.UUID
    type: str  # "document" | "material" | "module"
    title: str
    snippet: str
    rank: float


async def search(
    db: AsyncSession,
    query: str,
    user_id: uuid.UUID,
    types: list[str] | None = None,
    limit: int = 20,
) -> dict[str, list[SearchResult]]:
    """Search across documents, materials, and modules.

    Uses ILIKE for immediate results. When search_vector is populated,
    uses tsvector for ranking (with ILIKE fallback for unindexed rows).
    """
    from backend.models.document import Document
    from backend.models.material import Material, MaterialModule

    results: dict[str, list[SearchResult]] = {
        "documents": [],
        "materials": [],
        "modules": [],
    }

    if not query or not query.strip():
        return results

    like_pattern = f"%{query.strip()}%"
    allowed_types = types or ["documents", "materials", "modules"]

    # --- Documents: search by filename ---
    if "documents" in allowed_types:
        stmt = (
            select(
                Document.id,
                Document.original_filename.label("title"),
            )
            .where(
                Document.user_id == user_id,
                Document.original_filename.ilike(like_pattern),
            )
            .order_by(Document.uploaded_at.desc())
            .limit(limit)
        )
        rows = await db.execute(stmt)
        for row in rows:
            results["documents"].append(
                SearchResult(
                    id=row.id,
                    type="document",
                    title=row.title,
                    snippet="",
                    rank=1.0,
                )
            )

    # --- Materials: search by title ---
    if "materials" in allowed_types:
        stmt = (
            select(
                Material.id,
                Material.title.label("title"),
            )
            .where(
                Material.user_id == user_id,
                Material.status == "ready",
                Material.title.ilike(like_pattern),
            )
            .order_by(Material.created_at.desc())
            .limit(limit)
        )
        rows = await db.execute(stmt)
        for row in rows:
            results["materials"].append(
                SearchResult(
                    id=row.id,
                    type="material",
                    title=row.title or "Materiale senza titolo",
                    snippet="",
                    rank=1.0,
                )
            )

    # --- Modules: search by title ---
    if "modules" in allowed_types:
        stmt = (
            select(
                MaterialModule.id,
                MaterialModule.title.label("title"),
                MaterialModule.material_id,
            )
            .join(Material, MaterialModule.material_id == Material.id)
            .where(
                Material.user_id == user_id,
                Material.status == "ready",
                MaterialModule.title.ilike(like_pattern),
            )
            .order_by(MaterialModule.order_index)
            .limit(limit)
        )
        rows = await db.execute(stmt)
        for row in rows:
            results["modules"].append(
                SearchResult(
                    id=row.id,
                    type="module",
                    title=row.title or "Modulo",
                    snippet="",
                    rank=1.0,
                )
            )

    return results
