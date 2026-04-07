"""
WS5 Phase 1: Run metadata persistence repository.

Handles database operations for PipelineRunMetadata.
Uses async SQLAlchemy for PostgreSQL persistence.
"""

import logging
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from vopa.v14.db.tables import V14PipelineRunModel
from vopa.v14.ontology.run_metadata import PipelineRunMetadata

logger = logging.getLogger(__name__)


class RunMetadataRepository:
    """Repository for persisting pipeline run metadata."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialize repository with database session.

        Args:
            session: Async SQLAlchemy session
        """
        self.session = session

    async def save(self, metadata: PipelineRunMetadata) -> str:
        """Persist run metadata to database.

        Args:
            metadata: Run metadata to persist

        Returns:
            Run ID of saved metadata
        """
        data = metadata.to_dict()

        # Create ORM model from metadata dict
        run_model = V14PipelineRunModel(
            id=data["id"],
            ckb_id=data["ckb_id"],
            run_type=data["run_type"],
            status=data["status"],
            started_at=data["started_at"],
            completed_at=data["completed_at"],
            ontology_uri=data["ontology_uri"],
            ontology_version=data["ontology_version"],
            ontology_classes_count=data["ontology_classes_count"],
            ontology_relations_count=data["ontology_relations_count"],
            shacl_version=data["shacl_version"],
            shacl_shapes_hash=data["shacl_shapes_hash"],
            shacl_constraints_total=data["shacl_constraints_total"],
            shacl_blocking_constraints=data["shacl_blocking_constraints"],
            shacl_warning_constraints=data["shacl_warning_constraints"],
            triples_ingested=data["triples_ingested"],
            triples_shacl_passed=data["triples_shacl_passed"],
            triples_shacl_failed=data["triples_shacl_failed"],
            triples_unknown=data["triples_unknown"],
            triples_by_relation=data["triples_by_relation"],
            violations_breakdown=data["violations_breakdown"],
            component_versions=data["component_versions"],
            dual_mode_enabled=data["dual_mode_enabled"],
            kill_switch_active=data["kill_switch_active"],
            candidate_serving_enabled=data["candidate_serving_enabled"],
            metadata_json=data["metadata_json"],
        )

        self.session.add(run_model)
        await self.session.flush()

        logger.info(f"Saved pipeline run metadata: {metadata.run_id}")
        return metadata.run_id

    async def get_by_id(self, run_id: str) -> Optional[PipelineRunMetadata]:
        """Retrieve run metadata by ID.

        Args:
            run_id: Run ID to retrieve

        Returns:
            PipelineRunMetadata if found, None otherwise
        """
        stmt = select(V14PipelineRunModel).where(V14PipelineRunModel.id == run_id)
        result = await self.session.execute(stmt)
        run_model = result.scalar_one_or_none()

        if run_model is None:
            return None

        # Convert ORM model back to dataclass
        return PipelineRunMetadata(
            run_id=run_model.id,
            ckb_id=run_model.ckb_id,
            run_type=run_model.run_type,
            status=run_model.status,
            started_at=run_model.started_at,
            completed_at=run_model.completed_at,
            ontology_uri=run_model.ontology_uri,
            ontology_version=run_model.ontology_version,
            ontology_classes_count=run_model.ontology_classes_count,
            ontology_relations_count=run_model.ontology_relations_count,
            shacl_version=run_model.shacl_version,
            shacl_shapes_hash=run_model.shacl_shapes_hash,
            shacl_constraints_total=run_model.shacl_constraints_total,
            shacl_blocking_constraints=run_model.shacl_blocking_constraints,
            shacl_warning_constraints=run_model.shacl_warning_constraints,
            triples_ingested=run_model.triples_ingested,
            triples_shacl_passed=run_model.triples_shacl_passed,
            triples_shacl_failed=run_model.triples_shacl_failed,
            triples_unknown=run_model.triples_unknown,
            triples_by_relation=run_model.triples_by_relation,
            violations_breakdown=run_model.violations_breakdown,
            component_versions=run_model.component_versions,
            dual_mode_enabled=run_model.dual_mode_enabled,
            kill_switch_active=run_model.kill_switch_active,
            candidate_serving_enabled=run_model.candidate_serving_enabled,
            metadata_json=run_model.metadata_json,
        )

    async def get_by_ckb_id(self, ckb_id: str, limit: int = 10) -> list[PipelineRunMetadata]:
        """Retrieve run metadata for a CKB (most recent first).

        Args:
            ckb_id: CKB ID to retrieve runs for
            limit: Maximum number of runs to retrieve

        Returns:
            List of PipelineRunMetadata, ordered by started_at DESC
        """
        stmt = (
            select(V14PipelineRunModel)
            .where(V14PipelineRunModel.ckb_id == ckb_id)
            .order_by(V14PipelineRunModel.started_at.desc())
            .limit(limit)
        )
        result = await self.session.execute(stmt)
        run_models = result.scalars().all()

        return [
            PipelineRunMetadata(
                run_id=model.id,
                ckb_id=model.ckb_id,
                run_type=model.run_type,
                status=model.status,
                started_at=model.started_at,
                completed_at=model.completed_at,
                ontology_uri=model.ontology_uri,
                ontology_version=model.ontology_version,
                ontology_classes_count=model.ontology_classes_count,
                ontology_relations_count=model.ontology_relations_count,
                shacl_version=model.shacl_version,
                shacl_shapes_hash=model.shacl_shapes_hash,
                shacl_constraints_total=model.shacl_constraints_total,
                shacl_blocking_constraints=model.shacl_blocking_constraints,
                shacl_warning_constraints=model.shacl_warning_constraints,
                triples_ingested=model.triples_ingested,
                triples_shacl_passed=model.triples_shacl_passed,
                triples_shacl_failed=model.triples_shacl_failed,
                triples_unknown=model.triples_unknown,
                triples_by_relation=model.triples_by_relation,
                violations_breakdown=model.violations_breakdown,
                component_versions=model.component_versions,
                dual_mode_enabled=model.dual_mode_enabled,
                kill_switch_active=model.kill_switch_active,
                candidate_serving_enabled=model.candidate_serving_enabled,
                metadata_json=model.metadata_json,
            )
            for model in run_models
        ]

    async def update(self, metadata: PipelineRunMetadata) -> None:
        """Update existing run metadata.

        Args:
            metadata: Updated run metadata
        """
        stmt = select(V14PipelineRunModel).where(V14PipelineRunModel.id == metadata.run_id)
        result = await self.session.execute(stmt)
        run_model = result.scalar_one_or_none()

        if run_model is None:
            logger.warning(f"Cannot update non-existent run: {metadata.run_id}")
            return

        # Update fields
        run_model.status = metadata.status
        run_model.completed_at = metadata.completed_at
        run_model.triples_ingested = metadata.triples_ingested
        run_model.triples_shacl_passed = metadata.triples_shacl_passed
        run_model.triples_shacl_failed = metadata.triples_shacl_failed
        run_model.triples_unknown = metadata.triples_unknown
        run_model.triples_by_relation = metadata.triples_by_relation
        run_model.violations_breakdown = metadata.violations_breakdown
        run_model.metadata_json = metadata.metadata_json

        await self.session.flush()
        logger.info(f"Updated pipeline run metadata: {metadata.run_id}")
