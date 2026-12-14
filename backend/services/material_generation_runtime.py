"""Runtime bridge: backend Material -> V15 CoursePackage -> backend projection."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from typing import Any

import redis.asyncio as aioredis
from miniopy_async import Minio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.document import Document as BackendDocument
from backend.models.document_image_asset import DocumentImageAsset
from backend.models.enums import DocumentStatus, MaterialStatus
from backend.models.material import Material, MaterialModule
from backend.models.project import ProjectDocument
from backend.services.course_config_adapter import (
    adapt_material_to_course_config,
    deserialize_course_config,
    serialize_course_config,
)
from backend.services.falkordb import get_chunks, get_entities, get_relations
from backend.services.material_canonical_store import (
    get_material_canonical_state,
    persist_material_canonical_state,
)
from backend.services.package_projection import project_package_to_material_rows
from backend.services.project_knowledge_store import (
    InMemoryCKBStore,
    load_project_knowledge_bundle,
)
from backend.services.sse import publish_material_progress
from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.factory import create_generation_pipeline, create_generation_service
from vopa.v14.generation.visual_asset_selector import (
    VisualAssetCandidate,
    apply_auto_visual_assets,
    rank_candidates_for_beat,
)
from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.blueprint import CourseBlueprint
from vopa.v14.models.ckb import (
    Chunk,
    Entity,
    EntitySource,
    Relation,
)
from vopa.v14.models.ckb import (
    Document as CKBDocument,
)
from vopa.v14.models.enums import (
    BloomLevel,
    DocumentFormat,
    PrerequisiteStrength,
    RelationType,
)
from vopa.v14.models.enums import (
    DocumentStatus as CKBStatus,
)
from vopa.v14.models.review import EditOperation, EditOperationType
from vopa.v14.models.runtime import CoursePackage
from vopa.v14.storage.metadata import CKBMetadata

logger = logging.getLogger(__name__)

GENERATION_ENGINE = "v15_generation_service_bridge"

_REGENERATION_SCOPES = {
    "full_module",
    "intro",
    "objectives",
    "beats_subset",
    "assessment_context",
}
_REWRITE_MODES = {"refine", "expand", "compress", "reframe", "simplify", "deepen"}
_PRESERVE_FIELDS = {"title", "objectives", "assessment", "notes", "speaker_notes"}
_RETRIEVAL_SCOPES = {"module_only", "module_plus_neighbors", "project_context"}


@dataclass(slots=True)
class _ProjectGraphDocument:
    id: str
    filename: str
    title: str
    language: str
    graph_name: str


class GraphBackedCKBStore:
    """Transitional store that reconstructs a project-level CKB from serving graphs."""

    def __init__(self, *, ckb_id: str, project_id: uuid.UUID, documents: list[_ProjectGraphDocument]) -> None:
        self.ckb_id = ckb_id
        self.project_id = project_id
        self.documents = documents

    def load(self, ckb_id: str) -> tuple[CompanyKnowledgeBase, CKBMetadata]:
        if ckb_id != self.ckb_id:
            raise KeyError(f"CKB not found: {ckb_id}")

        if not self.documents:
            raise KeyError(f"CKB {ckb_id} has no project documents")

        ckb = CompanyKnowledgeBase()
        graph_names = [document.graph_name for document in self.documents]
        graph_to_doc = {document.graph_name: document for document in self.documents}

        for document in self.documents:
            ckb.documents[document.id] = CKBDocument(
                id=document.id,
                filename=document.filename,
                title=document.title,
                status=CKBStatus.INDEXED,
                format=_infer_document_format(document.filename),
                language=document.language or "it",
            )
            ckb._doc_entity_index[document.id] = []

        entities_raw = get_entities(graph_names)
        relations_raw = get_relations(graph_names)
        chunks_raw = get_chunks(graph_names)

        entity_payloads: dict[str, dict[str, Any]] = {}
        chunk_entity_refs: dict[tuple[str, str], set[str]] = defaultdict(set)

        for item in entities_raw:
            name = str(item.get("name", "") or "").strip()
            graph_name = str(item.get("graph", "") or "").strip()
            if not name or graph_name not in graph_to_doc:
                continue

            document = graph_to_doc[graph_name]
            entity_id = _stable_entity_id(name)
            source = EntitySource(
                document_id=document.id,
                raw_text=str(item.get("definition", "") or "")[:2000],
            )

            payload = entity_payloads.setdefault(
                entity_id,
                {
                    "id": entity_id,
                    "canonical_name": name,
                    "entity_type": str(item.get("type", "concept") or "concept"),
                    "definition": str(item.get("definition", "") or ""),
                    "definition_source": document.id,
                    "aliases": set(),
                    "sources": [],
                    "confidence": 0.0,
                    "importance_score": 0.0,
                },
            )

            if len(source.raw_text) > len(payload["definition"]):
                payload["definition"] = source.raw_text
                payload["definition_source"] = document.id

            payload["sources"].append(source)
            payload["confidence"] = max(
                float(item.get("confidence", 0.0) or 0.0),
                payload["confidence"],
            )
            payload["importance_score"] = max(
                float(item.get("importance_score", 0.0) or 0.0),
                payload["importance_score"],
            )
            for alias in item.get("aliases", []) or []:
                alias_str = str(alias).strip()
                if alias_str:
                    payload["aliases"].add(alias_str)

            for raw_chunk_id in item.get("chunk_ids", []) or []:
                chunk_key = (document.id, str(raw_chunk_id))
                chunk_entity_refs[chunk_key].add(entity_id)

        for payload in entity_payloads.values():
            ckb.add_entity(
                Entity(
                    id=payload["id"],
                    canonical_name=payload["canonical_name"],
                    entity_type=payload["entity_type"],
                    definition=payload["definition"],
                    definition_source=payload["definition_source"],
                    winning_source_id=payload["definition_source"],
                    aliases=sorted(payload["aliases"]),
                    sources=payload["sources"],
                    confidence=payload["confidence"],
                    importance_score=payload["importance_score"],
                )
            )

        for item in chunks_raw:
            graph_name = str(item.get("graph", "") or "").strip()
            raw_chunk_id = str(item.get("chunk_id", "") or "").strip()
            if not raw_chunk_id or graph_name not in graph_to_doc:
                continue

            document = graph_to_doc[graph_name]
            chunk_id = _stable_chunk_id(document.id, raw_chunk_id)
            ckb.add_chunk(
                Chunk(
                    id=chunk_id,
                    document_id=document.id,
                    content=str(item.get("text", "") or ""),
                    section_title=_first_non_empty_text(
                        item.get("section_id"),
                        item.get("chapter_id"),
                    ),
                    page=_coerce_int(item.get("page")),
                    entity_ids=sorted(chunk_entity_refs.get((document.id, raw_chunk_id), set())),
                )
            )

        for item in relations_raw:
            graph_name = str(item.get("graph", "") or "").strip()
            if graph_name not in graph_to_doc:
                continue

            source_name = str(item.get("source", "") or "").strip()
            target_name = str(item.get("target", "") or "").strip()
            if not source_name or not target_name:
                continue

            source_entity_id = _stable_entity_id(source_name)
            target_entity_id = _stable_entity_id(target_name)
            if source_entity_id not in ckb.entities or target_entity_id not in ckb.entities:
                continue

            relation_type = _normalize_relation_type(item.get("type"))
            ckb.add_relation(
                Relation(
                    id=_stable_relation_id(
                        graph_name,
                        source_entity_id,
                        target_entity_id,
                        relation_type.value,
                        str(item.get("evidence_text", "") or ""),
                    ),
                    source_entity_id=source_entity_id,
                    target_entity_id=target_entity_id,
                    relation_type=relation_type,
                    confidence=float(item.get("confidence", 0.0) or 0.0),
                    evidence_text=str(item.get("evidence_text", "") or "")[:1000],
                    evidence_document_id=graph_to_doc[graph_name].id,
                    prerequisite_strength=(
                        PrerequisiteStrength.SOFT
                        if relation_type == RelationType.PREREQUISITE
                        else None
                    ),
                )
            )

        metadata = CKBMetadata.from_ckb(
            ckb,
            ckb_id=self.ckb_id,
            name=f"project_{self.project_id}",
            parser_used="graph_bridge",
            extraction_model="falkordb_projection",
        )
        return ckb, metadata

    def exists(self, ckb_id: str) -> bool:
        return ckb_id == self.ckb_id


async def generate_material(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    material_id: uuid.UUID,
) -> dict:
    """Generate a canonical V15 package and project it into backend material rows."""
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")

    material.status = MaterialStatus.GENERATING.value
    material.error_message = None
    await db.commit()

    await publish_material_progress(
        redis_conn,
        material.id,
        step="runtime_start",
        progress=0.0,
        message="Initializing canonical V15 generation runtime",
    )

    try:
        documents = await _load_project_documents(db, material)
        if not documents:
            raise RuntimeError(
                f"Project {material.project_id} has no ready documents with serving graphs"
            )

        selected_doc_ids = {str(doc_id) for doc_id in (material.source_document_ids or [])}
        if selected_doc_ids:
            missing = selected_doc_ids - {document.id for document in documents}
            if missing:
                raise RuntimeError(
                    f"Selected source documents are not ready for generation: {sorted(missing)}"
                )

        ckb_id, store, ckb_mode = await _load_project_ckb_store(
            db,
            material,
            documents,
        )

        await publish_material_progress(
            redis_conn,
            material.id,
            step="config_adapter",
            progress=0.15,
            message="Adapting material config to V15 CourseConfig",
        )
        adapted = adapt_material_to_course_config(
            material,
            project_document_ids=[document.id for document in documents],
        )
        course_config_json = serialize_course_config(adapted.config)

        settings = get_settings()
        generation_service = create_generation_service(
            store=store,
            openrouter_api_key=settings.openrouter_api_key,
            generation_model=settings.generation_model,
        )

        await publish_material_progress(
            redis_conn,
            material.id,
            step="blueprint_generation",
            progress=0.35,
            message="Generating V15 blueprint from project-level CKB bridge",
        )
        blueprint = await asyncio.to_thread(
            generation_service.generate_blueprint_from_stored,
            ckb_id,
            adapted.config,
        )

        await publish_material_progress(
            redis_conn,
            material.id,
            step="package_generation",
            progress=0.60,
            message="Generating canonical V15 course package",
        )
        ckb, _metadata = await asyncio.to_thread(store.load, ckb_id)
        pipeline = await asyncio.to_thread(
            create_generation_pipeline,
            ckb,
            None,
            settings.openrouter_api_key,
            settings.generation_model,
        )
        package = await asyncio.to_thread(
            pipeline.generate_package,
            adapted.config,
            blueprint,
        )
        await _apply_canonical_visual_asset_selection(
            db=db,
            material=material,
            package=package,
        )
        review_state = generation_service.get_review_state(package)

        await publish_material_progress(
            redis_conn,
            material.id,
            step="canonical_persistence",
            progress=0.78,
            message="Persisting canonical blueprint and package state",
        )
        state = await persist_material_canonical_state(
            db,
            material,
            ckb_id=ckb_id,
            course_config_json=course_config_json,
            blueprint=blueprint,
            package=package,
            review_state=review_state,
            generation_engine=GENERATION_ENGINE,
        )

        await publish_material_progress(
            redis_conn,
            material.id,
            step="projection",
            progress=0.90,
            message="Projecting canonical package into material modules",
            total_modules=len(package.modules),
        )
        await project_package_to_material_rows(
            db,
            material,
            package,
            config_warnings=adapted.warnings,
            generation_engine=GENERATION_ENGINE,
        )

        material.generation_stats = {
            **(material.generation_stats or {}),
            "runtime": GENERATION_ENGINE,
            "review_state": review_state,
            "canonical_state_version": state.package_version,
            "ckb_bridge": {
                "mode": ckb_mode,
                "project_document_count": len(documents),
            },
        }
        await db.commit()

        await publish_material_progress(
            redis_conn,
            material.id,
            step="generation_completed",
            progress=1.0,
            message=f"Generated {len(package.modules)} modules from canonical V15 package",
            total_modules=len(package.modules),
            done=True,
        )

        return {
            "modules_generated": len(package.modules),
            "modules_skipped": 0,
            "total_modules": len(package.modules),
            "package_id": package.id,
            "blueprint_id": blueprint.id,
            "ckb_id": ckb_id,
            "canonical_state_version": state.package_version,
            "generation_engine": GENERATION_ENGINE,
        }
    except Exception as exc:
        material.status = MaterialStatus.ERROR.value
        material.error_message = str(exc)[:2000]
        await db.commit()
        await publish_material_progress(
            redis_conn,
            material.id,
            step="generation_failed",
            progress=1.0,
            message=f"Canonical generation failed: {exc}",
            done=True,
        )
        logger.exception("material_generation_runtime_failed", extra={"material_id": str(material.id)})
        raise


async def regenerate_material_module(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    request: dict[str, Any] | str | None = None,
) -> dict:
    """Regenerate one module from the persisted canonical V15 package."""
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")

    result = await db.execute(
        select(MaterialModule).where(
            MaterialModule.id == module_id,
            MaterialModule.material_id == material_id,
        )
    )
    module = result.scalar_one_or_none()
    if module is None:
        raise ValueError(f"Module {module_id} not found")

    if not material.package_id:
        request_data = _coerce_regenerate_module_request_payload(request)
        return await _run_legacy_module_regeneration(
            db=db,
            redis_conn=redis_conn,
            material_id=material_id,
            module_id=module_id,
            instructions=request_data.get("instructions"),
        )

    if _canonical_projection_is_dirty(material):
        raise RuntimeError(
            "Canonical module regeneration is blocked because the material projection "
            "has diverged from the persisted V15 package"
        )

    if not module.canonical_module_id:
        raise RuntimeError(
            f"Module {module_id} is missing canonical_module_id and cannot be regenerated canonically"
        )

    state = await get_material_canonical_state(db, material.id)
    if state is None:
        raise RuntimeError(
            f"Material {material.id} has package linkage but no persisted canonical state"
        )

    try:
        package = CoursePackage.from_dict(state.package_json)
        blueprint = CourseBlueprint.from_dict(state.blueprint_json)
        contract = _normalize_regenerate_module_contract(
            package=package,
            module=module,
            raw_request=request,
        )
        module_idx = contract["module_idx"]
        total_modules = len(package.modules)

        await publish_material_progress(
            redis_conn,
            material.id,
            step="module_regeneration_start",
            progress=0.15,
            message="Loading canonical package for module regeneration",
            current_module=module_idx + 1,
            total_modules=total_modules,
        )

        documents = await _load_project_documents(db, material)
        if not documents:
            raise RuntimeError(
                f"Project {material.project_id} has no ready documents with serving graphs"
            )

        course_config = _build_regenerate_module_course_config(
            deserialize_course_config(state.course_config_json),
            contract,
        )
        ckb_id, store, _ckb_mode = await _load_project_ckb_store(
            db,
            material,
            documents,
            preferred_ckb_id=state.ckb_id,
        )

        settings = get_settings()
        generation_service = create_generation_service(
            store=store,
            openrouter_api_key=settings.openrouter_api_key,
            generation_model=settings.generation_model,
        )

        await publish_material_progress(
            redis_conn,
            material.id,
            step="module_regeneration_apply_edit",
            progress=0.45,
            message=(
                f"Regenerating module '{module.title}' "
                f"with scope '{contract['regeneration_scope']}'"
            ),
            current_module=module_idx + 1,
            total_modules=total_modules,
        )

        edit_reason = _resolve_regenerate_module_reason(module, contract)
        updated_package = await asyncio.to_thread(
            generation_service.apply_edit,
            ckb_id,
            package,
            EditOperation(
                operation=EditOperationType.REGENERATE_MODULE,
                params=contract,
                actor="backend_module_regenerate",
                reason=edit_reason,
            ),
            course_config,
        )
        await _apply_canonical_visual_asset_selection(
            db=db,
            material=material,
            package=updated_package,
        )
        _record_last_semantic_edit(
            updated_package,
            module=module,
            params=contract,
            reason=edit_reason,
        )
        review_state = generation_service.get_review_state(updated_package)

        await publish_material_progress(
            redis_conn,
            material.id,
            step="module_regeneration_persistence",
            progress=0.72,
            message="Persisting regenerated canonical package state",
            current_module=module_idx + 1,
            total_modules=total_modules,
        )
        persisted_state = await persist_material_canonical_state(
            db,
            material,
            ckb_id=ckb_id,
            course_config_json=state.course_config_json,
            blueprint=blueprint,
            package=updated_package,
            review_state=review_state,
            generation_engine=GENERATION_ENGINE,
        )

        await publish_material_progress(
            redis_conn,
            material.id,
            step="module_regeneration_projection",
            progress=0.88,
            message="Projecting regenerated module into the editor view",
            current_module=module_idx + 1,
            total_modules=total_modules,
        )
        await project_package_to_material_rows(
            db,
            material,
            updated_package,
            config_warnings=(material.generation_stats or {}).get("config_warnings"),
            generation_engine=GENERATION_ENGINE,
        )

        material.generation_stats = {
            **(material.generation_stats or {}),
            "runtime": GENERATION_ENGINE,
            "review_state": review_state,
            "canonical_state_version": persisted_state.package_version,
            "last_semantic_edit": _build_semantic_edit_metadata(
                operation=EditOperationType.REGENERATE_MODULE.value,
                params=contract,
                reason=edit_reason,
                instruction_handling="typed_regeneration_contract",
            ),
        }
        await db.commit()

        await publish_material_progress(
            redis_conn,
            material.id,
            step="module_regeneration_completed",
            progress=1.0,
            message=f"Regenerated module '{module.title}' from canonical V15 package",
            current_module=module_idx + 1,
            total_modules=total_modules,
            done=True,
        )

        return {
            "module_id": str(module_id),
            "canonical_module_id": module.canonical_module_id,
            "module_idx": module_idx,
            "regeneration_scope": contract["regeneration_scope"],
            "target_beat_indices": contract.get("target_beat_indices"),
            "rewrite_mode": contract["rewrite_mode"],
            "preserve": contract["preserve"],
            "target_bloom_level": contract.get("target_bloom_level"),
            "retrieval_scope": contract["retrieval_scope"],
            "package_id": updated_package.id,
            "canonical_state_version": persisted_state.package_version,
            "generation_engine": GENERATION_ENGINE,
            "status": "regenerated",
        }
    except Exception as exc:
        await db.rollback()
        await publish_material_progress(
            redis_conn,
            material_id,
            step="module_regeneration_failed",
            progress=1.0,
            message=f"Canonical module regeneration failed: {exc}",
            done=True,
        )
        logger.exception(
            "material_module_regeneration_failed",
            extra={
                "material_id": str(material_id),
                "module_id": str(module_id),
            },
        )
        raise


async def apply_material_course_edit(
    db: AsyncSession,
    material_id: uuid.UUID,
    operation_type: str | EditOperationType,
    params: dict[str, Any] | None = None,
    *,
    reason: str | None = None,
    actor: str = "backend_course_edit",
) -> dict:
    """Apply a semantic V15 edit to the canonical package and rebuild the projection."""
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")
    if not material.package_id:
        raise RuntimeError(
            f"Material {material_id} has no canonical package and cannot accept semantic edits"
        )
    if _canonical_projection_is_dirty(material):
        raise RuntimeError(
            "Canonical course edit is blocked because the material projection "
            "has diverged from the persisted V15 package"
        )

    state = await get_material_canonical_state(db, material.id)
    if state is None:
        raise RuntimeError(
            f"Material {material.id} has package linkage but no persisted canonical state"
        )

    documents = await _load_project_documents(db, material)
    if not documents:
        raise RuntimeError(
            f"Project {material.project_id} has no ready documents with serving graphs"
        )

    try:
        edit_type = (
            operation_type
            if isinstance(operation_type, EditOperationType)
            else EditOperationType(str(operation_type))
        )
    except ValueError as exc:
        raise ValueError(f"Unsupported course edit operation: {operation_type}") from exc

    try:
        package = CoursePackage.from_dict(state.package_json)
        blueprint = CourseBlueprint.from_dict(state.blueprint_json)
        course_config = deserialize_course_config(state.course_config_json)
        if edit_type == EditOperationType.REGENERATE_MODULE:
            normalized_params = await _normalize_regenerate_module_params(
                db=db,
                material_id=material.id,
                package=package,
                raw_params=params or {},
            )
            course_config = _build_regenerate_module_course_config(
                course_config,
                normalized_params,
            )
            edit_reason = (reason or "").strip() or _resolve_regenerate_module_reason_from_params(
                normalized_params
            )
            instruction_handling = "typed_regeneration_contract"
        else:
            normalized_params = await _normalize_edit_params(
                db=db,
                material_id=material.id,
                package=package,
                raw_params=params or {},
            )
            edit_reason = (reason or "").strip()
            instruction_handling = "none"
        edit = EditOperation(
            operation=edit_type,
            params=normalized_params,
            actor=actor,
            reason=edit_reason,
        )

        settings = get_settings()
        ckb_id, store, _ckb_mode = await _load_project_ckb_store(
            db,
            material,
            documents,
            preferred_ckb_id=state.ckb_id,
        )
        generation_service = create_generation_service(
            store=store,
            openrouter_api_key=settings.openrouter_api_key,
            generation_model=settings.generation_model,
        )
        updated_package = await asyncio.to_thread(
            generation_service.apply_edit,
            ckb_id,
            package,
            edit,
            course_config,
        )
        if edit_type in {
            EditOperationType.SPLIT_MODULE,
            EditOperationType.MERGE_MODULES,
            EditOperationType.MOVE_ENTITY,
            EditOperationType.SET_MODULE_BLOOM_TARGET,
            EditOperationType.FORCE_INCLUDE_TOPIC,
            EditOperationType.FORCE_EXCLUDE_TOPIC,
            EditOperationType.REGENERATE_MODULE,
            EditOperationType.ENABLE_AUTO_BEAT_VISUAL_ASSET,
        }:
            await _apply_canonical_visual_asset_selection(
                db=db,
                material=material,
                package=updated_package,
            )
        metadata = _build_semantic_edit_metadata(
            operation=edit.operation.value,
            params=normalized_params,
            reason=edit.reason,
            instruction_handling=instruction_handling,
        )
        _set_last_semantic_edit_metadata(updated_package, metadata)
        review_state = generation_service.get_review_state(updated_package)

        persisted_state = await persist_material_canonical_state(
            db,
            material,
            ckb_id=ckb_id,
            course_config_json=state.course_config_json,
            blueprint=blueprint,
            package=updated_package,
            review_state=review_state,
            generation_engine=GENERATION_ENGINE,
        )
        await project_package_to_material_rows(
            db,
            material,
            updated_package,
            config_warnings=(material.generation_stats or {}).get("config_warnings"),
            generation_engine=GENERATION_ENGINE,
        )
        material.generation_stats = {
            **(material.generation_stats or {}),
            "runtime": GENERATION_ENGINE,
            "review_state": review_state,
            "canonical_state_version": persisted_state.package_version,
            "last_semantic_edit": metadata,
        }
        await db.commit()

        return {
            "operation": edit.operation.value,
            "params": normalized_params,
            "package_id": updated_package.id,
            "canonical_state_version": persisted_state.package_version,
            "generation_engine": GENERATION_ENGINE,
            "review_state": review_state,
        }
    except Exception:
        await db.rollback()
        raise


async def _load_project_documents(
    db: AsyncSession,
    material: Material,
) -> list[_ProjectGraphDocument]:
    result = await db.execute(
        select(BackendDocument)
        .join(ProjectDocument, BackendDocument.id == ProjectDocument.document_id)
        .where(
            ProjectDocument.project_id == material.project_id,
            BackendDocument.status == DocumentStatus.READY.value,
        )
        .order_by(BackendDocument.processed_at.desc(), BackendDocument.uploaded_at.desc())
    )
    documents = []
    for document in result.scalars().all():
        graph_name = document.falkordb_graph_id or f"kg_{document.id}"
        documents.append(
            _ProjectGraphDocument(
                id=str(document.id),
                filename=document.filename,
                title=document.original_filename or document.filename,
                language=document.detected_language or "it",
                graph_name=graph_name,
            )
        )
    return documents


async def _load_project_ckb_store(
    db: AsyncSession,
    material: Material,
    documents: list[_ProjectGraphDocument],
    *,
    preferred_ckb_id: str | None = None,
) -> tuple[str, Any, str]:
    settings = get_settings()
    minio_client = Minio(
        settings.minio_endpoint,
        access_key=settings.minio_access_key,
        secret_key=settings.minio_secret_key,
        secure=getattr(settings, "minio_secure", False),
    )
    bundle = await load_project_knowledge_bundle(db, minio_client, material.project_id)
    ready_document_ids = {document.id for document in documents}
    if bundle is not None:
        bundle_document_ids = {str(doc_id) for doc_id in (bundle.record.document_ids or [])}
        bundle_ckb_id = bundle.record.ckb_id or bundle.metadata.ckb_id
        if ready_document_ids.issubset(bundle_document_ids) and (
            preferred_ckb_id is None or preferred_ckb_id == bundle_ckb_id
        ):
            return (
                bundle_ckb_id,
                InMemoryCKBStore(
                    ckb_id=bundle_ckb_id,
                    ckb=bundle.ckb,
                    metadata=bundle.metadata,
                ),
                "persisted_project_ckb",
            )

    ckb_id = preferred_ckb_id or f"project_{material.project_id}"
    return (
        ckb_id,
        GraphBackedCKBStore(
            ckb_id=ckb_id,
            project_id=material.project_id,
            documents=documents,
        ),
        "project_serving_graphs_fallback",
    )


def _stable_entity_id(name: str) -> str:
    digest = hashlib.sha1(name.strip().lower().encode("utf-8")).hexdigest()[:16]
    return f"ent_{digest}"


def _stable_chunk_id(document_id: str, raw_chunk_id: str) -> str:
    digest = hashlib.sha1(f"{document_id}:{raw_chunk_id}".encode()).hexdigest()[:16]
    return f"chk_{digest}"


def _stable_relation_id(
    graph_name: str,
    source_entity_id: str,
    target_entity_id: str,
    relation_type: str,
    evidence_text: str,
) -> str:
    digest = hashlib.sha1(
        f"{graph_name}:{source_entity_id}:{target_entity_id}:{relation_type}:{evidence_text}".encode()
    ).hexdigest()[:16]
    return f"rel_{digest}"


def _normalize_relation_type(value: Any) -> RelationType:
    normalized = str(value or "").strip().lower()
    mapping = {
        "is_a": RelationType.IS_A,
        "prerequisite": RelationType.PREREQUISITE,
        "part_of": RelationType.PART_OF,
        "related_to": RelationType.RELATED_TO,
        "uses": RelationType.USES,
        "example_of": RelationType.EXAMPLE_OF,
        "causes": RelationType.CAUSES,
        "contrasts_with": RelationType.CONTRASTS_WITH,
    }
    return mapping.get(normalized, RelationType.RELATED_TO)


def _infer_document_format(filename: str) -> DocumentFormat:
    lower = (filename or "").lower()
    if lower.endswith(".docx"):
        return DocumentFormat.DOCX
    if lower.endswith(".md"):
        return DocumentFormat.MD
    if lower.endswith(".html") or lower.endswith(".htm"):
        return DocumentFormat.HTML
    if lower.endswith(".pptx"):
        return DocumentFormat.PPTX
    if lower.endswith(".txt"):
        return DocumentFormat.TXT
    return DocumentFormat.PDF


def _coerce_int(value: Any) -> int | None:
    if value in (None, ""):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _first_non_empty_text(*values: Any) -> str | None:
    for value in values:
        text = str(value or "").strip()
        if text:
            return text
    return None


def _canonical_projection_is_dirty(material: Material) -> bool:
    return bool((material.generation_stats or {}).get("canonical_projection_dirty"))


async def get_material_beat_image_candidates(
    db: AsyncSession,
    material_id: uuid.UUID,
    beat_id: str,
) -> dict[str, Any]:
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")
    if not material.package_id:
        raise RuntimeError(
            f"Material {material_id} has no canonical package and cannot serve beat image candidates"
        )
    if _canonical_projection_is_dirty(material):
        raise RuntimeError(
            "Beat image candidates are blocked because the material projection "
            "has diverged from the persisted V15 package"
        )

    state = await get_material_canonical_state(db, material.id)
    if state is None:
        raise RuntimeError(
            f"Material {material.id} has package linkage but no persisted canonical state"
        )

    package = CoursePackage.from_dict(state.package_json)
    module_idx, module, beat = _resolve_canonical_beat_location(package, beat_id)
    candidates = await _load_visual_asset_candidates(db, material)
    ranked = rank_candidates_for_beat(module, beat.id, candidates)
    current_asset_id = (
        beat.visual_assets[0].document_image_asset_id
        if beat.visual_assets
        else None
    )

    return {
        "module_idx": module_idx,
        "module_id": module.id,
        "beat": {
            "id": beat.id,
            "type": beat.type.value if hasattr(beat.type, "value") else str(beat.type),
            "topic": beat.topic,
            "visual_asset_state": beat.visual_asset_state,
            "current_document_image_asset_id": current_asset_id,
        },
        "candidates": [
            {
                "document_image_asset_id": candidate.document_image_asset_id,
                "image_id": candidate.image_id,
                "source_document_id": candidate.source_document_id,
                "page": candidate.page,
                "caption": candidate.caption,
                "alt_text": candidate.alt_text,
                "analysis_confidence": candidate.analysis_confidence,
                "source_heading": candidate.source_heading,
                "selected": candidate.document_image_asset_id == current_asset_id,
            }
            for candidate in ranked
        ],
        "visual_asset_warnings": list(
            (package.generation_metadata or {}).get("visual_asset_warnings") or []
        ),
    }


async def _apply_canonical_visual_asset_selection(
    *,
    db: AsyncSession,
    material: Material,
    package: CoursePackage,
) -> None:
    candidates = await _load_visual_asset_candidates(db, material)
    if not candidates:
        return

    warned_module_ids = _visual_asset_warning_module_ids(package)
    for module in package.modules:
        if module.id in warned_module_ids:
            continue
        apply_auto_visual_assets(module, candidates)


async def _load_visual_asset_candidates(
    db: AsyncSession,
    material: Material,
) -> list[VisualAssetCandidate]:
    document_ids = await _material_visual_asset_document_ids(db, material)
    if not document_ids:
        return []

    stmt = (
        select(DocumentImageAsset)
        .where(DocumentImageAsset.document_id.in_(document_ids))
        .where(DocumentImageAsset.analysis_status.in_(["completed", "ready"]))
        .order_by(DocumentImageAsset.page.asc(), DocumentImageAsset.image_index.asc())
    )
    result = await db.execute(stmt)
    rows = list(result.scalars().all())
    candidates: list[VisualAssetCandidate] = []
    for row in rows:
        candidate_entity_ids = [
            _stable_entity_id(str(name))
            for name in (row.candidate_entities or [])
            if str(name or "").strip()
        ]
        candidates.append(
            VisualAssetCandidate(
                document_image_asset_id=str(row.id),
                image_id=row.image_id,
                source_document_id=str(row.document_id),
                page=row.page,
                caption=(row.heading or row.description_short or None),
                alt_text=(row.description_short or row.heading or None),
                analysis_confidence=row.analysis_confidence,
                source_heading=row.heading,
                decorative_candidate=bool(row.decorative_candidate),
                candidate_entity_ids=candidate_entity_ids,
            )
        )
    return candidates


async def _material_visual_asset_document_ids(
    db: AsyncSession,
    material: Material,
) -> list[uuid.UUID]:
    if material.source_document_ids:
        return list(material.source_document_ids)

    result = await db.execute(
        select(ProjectDocument.document_id).where(
            ProjectDocument.project_id == material.project_id
        )
    )
    return [row[0] for row in result.all()]


def _visual_asset_warning_module_ids(package: CoursePackage) -> set[str]:
    warnings = list((package.generation_metadata or {}).get("visual_asset_warnings") or [])
    return {
        str(item.get("module_id"))
        for item in warnings
        if item.get("type") == "manual_state_dropped" and item.get("module_id")
    }


async def _normalize_edit_params(
    *,
    db: AsyncSession,
    material_id: uuid.UUID,
    package: CoursePackage,
    raw_params: dict[str, Any],
) -> dict[str, Any]:
    params = dict(raw_params or {})
    material = await db.get(Material, material_id)
    if material is None:
        raise RuntimeError(f"Material {material_id} not found")

    if "module_id" in params and "module_idx" not in params:
        module = await _load_material_module_by_id(db, material_id, params.pop("module_id"))
        params["module_idx"] = _resolve_canonical_module_index(package, module)
        params.setdefault("canonical_module_id", module.canonical_module_id)

    if "beat_id" in params and "module_idx" not in params:
        module_idx, module, _beat = _resolve_canonical_beat_location(package, params["beat_id"])
        params["module_idx"] = module_idx
        params.setdefault("canonical_module_id", module.id)

    if "module_ids" in params and "module_indices" not in params:
        module_rows = [
            await _load_material_module_by_id(db, material_id, module_id)
            for module_id in (params.pop("module_ids") or [])
        ]
        params["module_indices"] = [
            _resolve_canonical_module_index(package, module)
            for module in module_rows
        ]
        params.setdefault(
            "canonical_module_ids",
            [module.canonical_module_id for module in module_rows if module.canonical_module_id],
        )

    if "from_module_id" in params and "from_module_idx" not in params:
        module = await _load_material_module_by_id(db, material_id, params.pop("from_module_id"))
        params["from_module_idx"] = _resolve_canonical_module_index(package, module)
        params.setdefault("from_canonical_module_id", module.canonical_module_id)

    if "to_module_id" in params and "to_module_idx" not in params:
        module = await _load_material_module_by_id(db, material_id, params.pop("to_module_id"))
        params["to_module_idx"] = _resolve_canonical_module_index(package, module)
        params.setdefault("to_canonical_module_id", module.canonical_module_id)

    if "module_idx" in params:
        params["module_idx"] = int(params["module_idx"])
    if "module_indices" in params:
        params["module_indices"] = [int(value) for value in params["module_indices"]]
    if "from_module_idx" in params:
        params["from_module_idx"] = int(params["from_module_idx"])
    if "to_module_idx" in params:
        params["to_module_idx"] = int(params["to_module_idx"])
    if "split_after_beat_idx" in params:
        params["split_after_beat_idx"] = int(params["split_after_beat_idx"])

    if "beat_id" in params:
        params["beat_id"] = str(params["beat_id"])

    if "document_image_asset_id" in params:
        asset = await _load_document_image_asset_for_material_scope(
            db=db,
            material=material,
            document_image_asset_id=params["document_image_asset_id"],
        )
        params["document_image_asset_id"] = str(asset.id)
        params.setdefault("image_id", asset.image_id)
        params.setdefault("source_document_id", str(asset.document_id))
        params.setdefault("page", asset.page)
        params.setdefault("caption", asset.heading or asset.description_short)
        params.setdefault("alt_text", asset.description_short or asset.heading)
        params.setdefault("analysis_confidence", asset.analysis_confidence)
        params.setdefault("source_heading", asset.heading)

    return params


async def _normalize_regenerate_module_params(
    *,
    db: AsyncSession,
    material_id: uuid.UUID,
    package: CoursePackage,
    raw_params: dict[str, Any],
) -> dict[str, Any]:
    params = await _normalize_edit_params(
        db=db,
        material_id=material_id,
        package=package,
        raw_params=raw_params,
    )
    if "module_idx" not in params:
        raise ValueError("regenerate_module requires 'module_id' or 'module_idx'")
    module_idx = int(params["module_idx"])
    if module_idx < 0 or module_idx >= len(package.modules):
        raise ValueError(f"Module index {module_idx} out of range")

    scope = str(params.get("regeneration_scope") or "full_module").strip() or "full_module"
    if scope not in _REGENERATION_SCOPES:
        raise ValueError(
            f"Unsupported regeneration_scope '{scope}'. Valid: {sorted(_REGENERATION_SCOPES)}"
        )

    rewrite_mode = str(params.get("rewrite_mode") or "refine").strip() or "refine"
    if rewrite_mode not in _REWRITE_MODES:
        raise ValueError(
            f"Unsupported rewrite_mode '{rewrite_mode}'. Valid: {sorted(_REWRITE_MODES)}"
        )

    retrieval_scope = str(params.get("retrieval_scope") or "module_only").strip() or "module_only"
    if retrieval_scope not in _RETRIEVAL_SCOPES:
        raise ValueError(
            f"Unsupported retrieval_scope '{retrieval_scope}'. Valid: {sorted(_RETRIEVAL_SCOPES)}"
        )

    preserve_raw = params.get("preserve") or []
    if not isinstance(preserve_raw, list):
        raise ValueError("preserve must be a list of field names")
    preserve: list[str] = []
    for item in preserve_raw:
        field_name = str(item or "").strip()
        if field_name not in _PRESERVE_FIELDS:
            raise ValueError(
                f"Unsupported preserve field '{field_name}'. Valid: {sorted(_PRESERVE_FIELDS)}"
            )
        if field_name not in preserve:
            preserve.append(field_name)

    target_beat_indices_raw = params.get("target_beat_indices")
    target_beat_indices: list[int] | None = None
    if target_beat_indices_raw is not None:
        if not isinstance(target_beat_indices_raw, list) or not target_beat_indices_raw:
            raise ValueError("target_beat_indices must be a non-empty list when provided")
        target_beat_indices = []
        for value in target_beat_indices_raw:
            idx = int(value)
            if idx not in target_beat_indices:
                target_beat_indices.append(idx)

    module_beats = package.modules[module_idx].skeleton.beats if package.modules[module_idx].skeleton else []
    if scope == "beats_subset":
        if not target_beat_indices:
            raise ValueError("beats_subset regeneration requires target_beat_indices")
        invalid = [
            idx for idx in target_beat_indices if idx < 0 or idx >= len(module_beats)
        ]
        if invalid:
            raise ValueError(
                f"target_beat_indices out of range for module {module_idx}: {invalid}"
            )
    elif target_beat_indices is not None:
        raise ValueError("target_beat_indices are only allowed for beats_subset regeneration")

    target_bloom_level = params.get("target_bloom_level")
    if target_bloom_level is not None:
        target_bloom_level = str(target_bloom_level).strip()
        if target_bloom_level not in {level.value for level in BloomLevel}:
            raise ValueError(
                f"Unsupported target_bloom_level '{target_bloom_level}'. Valid: {[level.value for level in BloomLevel]}"
            )

    instructions = str(params.get("instructions") or "").strip()
    reason = str(params.get("reason") or "").strip()
    if not instructions and not reason:
        raise ValueError("regenerate_module requires instructions or reason")

    return {
        "module_idx": module_idx,
        "canonical_module_id": params.get("canonical_module_id") or package.modules[module_idx].id,
        "regeneration_scope": scope,
        "target_beat_indices": target_beat_indices,
        "rewrite_mode": rewrite_mode,
        "preserve": preserve,
        "target_bloom_level": target_bloom_level,
        "retrieval_scope": retrieval_scope,
        "instructions": instructions,
        "reason": reason,
    }


def _coerce_regenerate_module_request_payload(
    request: dict[str, Any] | str | None,
) -> dict[str, Any]:
    if request is None:
        return {}
    if isinstance(request, dict):
        return dict(request)
    return {"instructions": str(request)}


def _normalize_regenerate_module_contract(
    *,
    package: CoursePackage,
    module: MaterialModule,
    raw_request: dict[str, Any] | str | None,
) -> dict[str, Any]:
    request = _coerce_regenerate_module_request_payload(raw_request)
    module_idx = _resolve_canonical_module_index(package, module)
    params = {
        "module_idx": module_idx,
        "canonical_module_id": module.canonical_module_id,
        **request,
    }

    scope = str(params.get("regeneration_scope") or "full_module").strip() or "full_module"
    if scope not in _REGENERATION_SCOPES:
        raise ValueError(
            f"Unsupported regeneration_scope '{scope}'. Valid: {sorted(_REGENERATION_SCOPES)}"
        )

    rewrite_mode = str(params.get("rewrite_mode") or "refine").strip() or "refine"
    if rewrite_mode not in _REWRITE_MODES:
        raise ValueError(
            f"Unsupported rewrite_mode '{rewrite_mode}'. Valid: {sorted(_REWRITE_MODES)}"
        )

    retrieval_scope = str(params.get("retrieval_scope") or "module_only").strip() or "module_only"
    if retrieval_scope not in _RETRIEVAL_SCOPES:
        raise ValueError(
            f"Unsupported retrieval_scope '{retrieval_scope}'. Valid: {sorted(_RETRIEVAL_SCOPES)}"
        )

    preserve_raw = params.get("preserve") or []
    if not isinstance(preserve_raw, list):
        raise ValueError("preserve must be a list of field names")
    preserve: list[str] = []
    for item in preserve_raw:
        field_name = str(item or "").strip()
        if field_name not in _PRESERVE_FIELDS:
            raise ValueError(
                f"Unsupported preserve field '{field_name}'. Valid: {sorted(_PRESERVE_FIELDS)}"
            )
        if field_name not in preserve:
            preserve.append(field_name)

    target_beat_indices_raw = params.get("target_beat_indices")
    target_beat_indices: list[int] | None = None
    if target_beat_indices_raw is not None:
        if not isinstance(target_beat_indices_raw, list) or not target_beat_indices_raw:
            raise ValueError("target_beat_indices must be a non-empty list when provided")
        target_beat_indices = []
        for value in target_beat_indices_raw:
            idx = int(value)
            if idx not in target_beat_indices:
                target_beat_indices.append(idx)

    module_beats = package.modules[module_idx].skeleton.beats if package.modules[module_idx].skeleton else []
    if scope == "beats_subset":
        if not target_beat_indices:
            raise ValueError("beats_subset regeneration requires target_beat_indices")
        invalid = [
            idx for idx in target_beat_indices if idx < 0 or idx >= len(module_beats)
        ]
        if invalid:
            raise ValueError(
                f"target_beat_indices out of range for module {module_idx}: {invalid}"
            )
    elif target_beat_indices is not None:
        raise ValueError("target_beat_indices are only allowed for beats_subset regeneration")

    target_bloom_level = params.get("target_bloom_level")
    if target_bloom_level is not None:
        target_bloom_level = str(target_bloom_level).strip()
        if target_bloom_level not in {level.value for level in BloomLevel}:
            raise ValueError(
                f"Unsupported target_bloom_level '{target_bloom_level}'. Valid: {[level.value for level in BloomLevel]}"
            )

    instructions = str(params.get("instructions") or "").strip()
    reason = str(params.get("reason") or "").strip()
    if not instructions and not reason:
        raise ValueError("regenerate_module requires instructions or reason")

    return {
        "module_idx": module_idx,
        "canonical_module_id": module.canonical_module_id,
        "regeneration_scope": scope,
        "target_beat_indices": target_beat_indices,
        "rewrite_mode": rewrite_mode,
        "preserve": preserve,
        "target_bloom_level": target_bloom_level,
        "retrieval_scope": retrieval_scope,
        "instructions": instructions,
        "reason": reason,
    }


def _build_regenerate_module_course_config(
    course_config,
    contract: dict[str, Any],
):
    config = deepcopy(course_config)
    existing = config.admin_instructions
    if isinstance(existing, AdminInstructions):
        admin = deepcopy(existing)
    elif isinstance(existing, dict):
        admin = AdminInstructions.from_dict(existing)
    elif isinstance(existing, str) and existing.strip():
        admin = AdminInstructions(notes=existing.strip())
    else:
        admin = AdminInstructions()

    regen_notes = _render_regeneration_contract_notes(contract)
    admin.notes = "\n\n".join(part for part in [admin.notes.strip(), regen_notes] if part)
    admin.regeneration_contract = deepcopy(contract)
    custom_profile = _rewrite_mode_to_custom_profile(contract.get("rewrite_mode"))
    if custom_profile is not None:
        admin.custom_profile = custom_profile
    config.admin_instructions = admin
    return config


def _render_regeneration_contract_notes(contract: dict[str, Any]) -> str:
    lines = [
        "Typed regeneration contract:",
        f"- scope: {contract.get('regeneration_scope', 'full_module')}",
        f"- rewrite_mode: {contract.get('rewrite_mode', 'refine')}",
        f"- retrieval_scope: {contract.get('retrieval_scope', 'module_only')}",
    ]
    target_beat_indices = contract.get("target_beat_indices") or []
    if target_beat_indices:
        lines.append(f"- target_beat_indices: {target_beat_indices}")
    preserve = contract.get("preserve") or []
    if preserve:
        lines.append(f"- preserve: {preserve}")
    if contract.get("target_bloom_level"):
        lines.append(f"- target_bloom_level: {contract['target_bloom_level']}")
    if contract.get("instructions"):
        lines.append(f"- instructions: {contract['instructions']}")
    if contract.get("reason"):
        lines.append(f"- reason: {contract['reason']}")
    return "\n".join(lines)


def _rewrite_mode_to_custom_profile(rewrite_mode: Any) -> dict[str, Any] | None:
    normalized = str(rewrite_mode or "").strip().lower()
    if normalized in {"compress", "simplify"}:
        return {
            "entities_per_module": 4,
            "beat_sequence": ["hook", "teach", "check", "recap"],
            "bloom_range": ["remember", "understand", "apply"],
            "depth": "minimal",
            "assessment": True,
        }
    return None


def _resolve_regenerate_module_reason(module: MaterialModule, contract: dict[str, Any]) -> str:
    return _resolve_regenerate_module_reason_from_params(
        contract,
        fallback=f"Regenerate module {module.canonical_module_id}",
    )


def _resolve_regenerate_module_reason_from_params(
    contract: dict[str, Any],
    *,
    fallback: str = "Regenerate module",
) -> str:
    reason = str(contract.get("reason") or "").strip()
    if reason:
        return reason
    instructions = str(contract.get("instructions") or "").strip()
    if instructions:
        return instructions
    return fallback


async def _load_material_module_by_id(
    db: AsyncSession,
    material_id: uuid.UUID,
    module_id: Any,
) -> MaterialModule:
    module_uuid = module_id if isinstance(module_id, uuid.UUID) else uuid.UUID(str(module_id))
    result = await db.execute(
        select(MaterialModule).where(
            MaterialModule.id == module_uuid,
            MaterialModule.material_id == material_id,
        )
    )
    module = result.scalar_one_or_none()
    if module is None:
        raise RuntimeError(f"Material module {module_id} not found for material {material_id}")
    if not module.canonical_module_id:
        raise RuntimeError(
            f"Material module {module_id} has no canonical_module_id and cannot be used in semantic edits"
        )
    return module


def _resolve_canonical_module_index(package: CoursePackage, module: MaterialModule) -> int:
    for idx, candidate in enumerate(package.modules):
        if candidate.id == module.canonical_module_id:
            return idx

    legacy_candidates = {module.order_index}
    if isinstance(module.order_index, int) and module.order_index > 0:
        legacy_candidates.add(module.order_index - 1)

    for idx, candidate in enumerate(package.modules):
        if candidate.sequence_order in legacy_candidates or idx in legacy_candidates:
            return idx

    raise RuntimeError(
        f"Canonical module {module.canonical_module_id} not found inside package {package.id}"
    )


def _resolve_canonical_beat_location(
    package: CoursePackage,
    beat_id: Any,
):
    beat_id_str = str(beat_id or "").strip()
    for module_idx, module in enumerate(package.modules):
        for beat in module.skeleton.beats if module.skeleton else []:
            if beat.id == beat_id_str:
                return module_idx, module, beat
    raise RuntimeError(f"Canonical beat {beat_id_str} not found inside package {package.id}")


async def _load_document_image_asset_for_material_scope(
    *,
    db: AsyncSession,
    material: Material,
    document_image_asset_id: Any,
) -> DocumentImageAsset:
    asset_uuid = (
        document_image_asset_id
        if isinstance(document_image_asset_id, uuid.UUID)
        else uuid.UUID(str(document_image_asset_id))
    )
    asset = await db.get(DocumentImageAsset, asset_uuid)
    if asset is None:
        raise RuntimeError(f"Document image asset {document_image_asset_id} not found")

    allowed_document_ids = set(await _material_visual_asset_document_ids(db, material))
    if asset.document_id not in allowed_document_ids:
        raise RuntimeError(
            f"Document image asset {document_image_asset_id} is outside the material source scope"
        )
    if asset.analysis_status not in {"completed", "ready"}:
        raise RuntimeError(
            f"Document image asset {document_image_asset_id} is not ready for canonical use"
        )
    return asset


def _record_last_semantic_edit(
    package: CoursePackage,
    *,
    module: MaterialModule,
    params: dict[str, Any],
    reason: str,
) -> None:
    semantic_params = {
        **params,
        "module_id": str(module.id),
        "canonical_module_id": module.canonical_module_id,
    }
    _set_last_semantic_edit_metadata(
        package,
        _build_semantic_edit_metadata(
            operation=EditOperationType.REGENERATE_MODULE.value,
            params=semantic_params,
            reason=reason,
            instruction_handling="typed_regeneration_contract",
        ),
    )


def _set_last_semantic_edit_metadata(package: CoursePackage, metadata: dict[str, Any]) -> None:
    generation_metadata = dict(package.generation_metadata or {})
    generation_metadata["last_semantic_edit"] = metadata
    package.generation_metadata = generation_metadata


def _build_semantic_edit_metadata(
    *,
    operation: str,
    params: dict[str, Any],
    reason: str,
    instruction_handling: str,
) -> dict[str, Any]:
    return {
        "operation": operation,
        "params": params,
        "reason": reason,
        "instruction_handling": instruction_handling,
    }


async def _run_legacy_module_regeneration(
    *,
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    material_id: uuid.UUID,
    module_id: uuid.UUID,
    instructions: str | None,
) -> dict:
    from backend.services.content_generator import regenerate_module as legacy_regenerate_module

    return await legacy_regenerate_module(
        db=db,
        redis_conn=redis_conn,
        material_id=material_id,
        module_id=module_id,
        instructions=instructions,
    )
