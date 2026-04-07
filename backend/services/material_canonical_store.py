"""Persistence helpers for canonical V15 material state."""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.material import Material, MaterialCanonicalState
from vopa.v14.models.blueprint import CourseBlueprint
from vopa.v14.models.runtime import CoursePackage


async def get_material_canonical_state(
    db: AsyncSession,
    material_id: uuid.UUID,
) -> MaterialCanonicalState | None:
    result = await db.execute(
        select(MaterialCanonicalState).where(
            MaterialCanonicalState.material_id == material_id
        )
    )
    return result.scalar_one_or_none()


async def persist_material_canonical_state(
    db: AsyncSession,
    material: Material,
    *,
    ckb_id: str,
    course_config_json: dict,
    blueprint: CourseBlueprint,
    package: CoursePackage,
    review_state: dict | None,
    generation_engine: str = "v15_generation_service",
) -> MaterialCanonicalState:
    """Upsert the canonical V15 package snapshot for a material."""
    state = await get_material_canonical_state(db, material.id)
    package_version = 1 if state is None else (state.package_version or 0) + 1
    package.generation_metadata = {
        **(package.generation_metadata or {}),
        "canonical_state_version": package_version,
    }
    blueprint_json = blueprint.to_dict()
    package_json = package.to_dict()

    if state is None:
        state = MaterialCanonicalState(
            material_id=material.id,
            ckb_id=ckb_id,
            course_config_json=course_config_json,
            blueprint_json=blueprint_json,
            package_json=package_json,
            package_id=package.id,
            blueprint_id=blueprint.id,
            review_state=review_state,
            generation_engine=generation_engine,
            package_version=package_version,
        )
        db.add(state)
    else:
        state.ckb_id = ckb_id
        state.course_config_json = course_config_json
        state.blueprint_json = blueprint_json
        state.package_json = package_json
        state.package_id = package.id
        state.blueprint_id = blueprint.id
        state.review_state = review_state
        state.generation_engine = generation_engine
        state.package_version = package_version

    material.ckb_id = ckb_id
    material.package_id = package.id
    material.blueprint_id = blueprint.id

    await db.flush()
    return state


async def load_material_course_package(
    db: AsyncSession,
    material_id: uuid.UUID,
) -> CoursePackage | None:
    state = await get_material_canonical_state(db, material_id)
    if state is None:
        return None
    return CoursePackage.from_dict(state.package_json)
