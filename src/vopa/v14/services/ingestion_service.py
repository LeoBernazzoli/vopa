"""IngestionService — wraps IngestionPipeline with CKB persistence."""

import logging
import time
from pathlib import Path
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from vopa.v14.ingestion.pipeline import IngestionPipeline
from vopa.v14.ontology.run_metadata import (
    complete_run,
    create_run_metadata,
    update_triple_metrics,
)
from vopa.v14.ontology.run_metadata_repository import RunMetadataRepository
from vopa.v14.storage.metadata import CKBMetadata
from vopa.v14.storage.protocol import CKBStoreProtocol

logger = logging.getLogger(__name__)


class IngestionService:
    """Ingest a document and persist the resulting CKB.

    Supports both sync (SQLite) and async (PostgreSQL) run metadata persistence.
    """

    def __init__(
        self,
        pipeline: IngestionPipeline,
        store: CKBStoreProtocol,
        db_session: AsyncSession | None = None,
        shacl_shapes_path: Path | str | None = None,
    ) -> None:
        """Initialize IngestionService.

        Args:
            pipeline: Ingestion pipeline instance
            store: CKB storage backend
            db_session: Optional async database session for run metadata persistence
            shacl_shapes_path: Optional path to SHACL shapes file for hash calculation
        """
        self.pipeline = pipeline
        self.store = store
        self.db_session = db_session
        self.shacl_shapes_path = shacl_shapes_path

    def ingest_and_save(
        self,
        filepath: str | list[dict[str, Any]],
        name: str | None = None,
        parser_used: str = "pymupdf",
        extraction_model: str = "simple",
        page_range: str | None = None,
        **kwargs,
    ) -> str:
        """Ingest file via pipeline, then save CKB to store.

        NOTE: This method does NOT persist run metadata to PostgreSQL.
        Use async_ingest_and_save() for full run metadata tracking.

        Returns:
            ckb_id of the saved CKB.
        """
        t0 = time.time()

        source_filename: str
        if isinstance(filepath, list):
            self.pipeline.ingest_files(filepath)
            source_names = [Path(item["path"]).name for item in filepath if item.get("path")]
            if not source_names:
                raise ValueError("ingest_and_save received an empty file list")
            source_filename = (
                source_names[0]
                if len(source_names) == 1
                else f"{source_names[0]} +{len(source_names) - 1}"
            )
        else:
            self.pipeline.ingest_file(filepath, page_range=page_range, **kwargs)
            source_filename = Path(filepath).name

        elapsed = time.time() - t0

        ckb = self.pipeline.ckb
        metadata = CKBMetadata.from_ckb(
            ckb,
            name=name,
            source_filename=source_filename,
            source_file_hash="",
            page_range=page_range,
            parser_used=parser_used,
            extraction_model=extraction_model,
            ingestion_time_seconds=elapsed,
        )

        return self.store.save(ckb, metadata)

    async def async_ingest_and_save(
        self,
        filepath: str | list[dict[str, Any]],
        name: str | None = None,
        parser_used: str = "pymupdf",
        extraction_model: str = "simple",
        page_range: str | None = None,
        **kwargs,
    ) -> tuple[str, str]:
        """Ingest file via pipeline, save CKB, and persist run metadata.

        This async version captures and persists run metadata to PostgreSQL
        if db_session is configured.

        Args:
            filepath: Path to file or list of file dicts
            name: Optional name for the CKB
            parser_used: Parser identifier
            extraction_model: Extraction model identifier
            page_range: Optional page range for the ingestion
            **kwargs: Additional arguments passed to pipeline

        Returns:
            Tuple of (ckb_id, run_id)
        """
        # Create run metadata
        run_metadata = None
        if self.db_session is not None:
            # We'll get the CKB ID after ingestion, so create with placeholder
            run_metadata = create_run_metadata(
                ckb_id="pending",
                run_type="ingestion",
                shacl_shapes_path=self.shacl_shapes_path,
            )

        try:
            t0 = time.time()

            # Perform ingestion (sync operation)
            source_filename: str
            if isinstance(filepath, list):
                self.pipeline.ingest_files(filepath)
                source_names = [Path(item["path"]).name for item in filepath if item.get("path")]
                if not source_names:
                    raise ValueError("ingest_and_save received an empty file list")
                source_filename = (
                    source_names[0]
                    if len(source_names) == 1
                    else f"{source_names[0]} +{len(source_names) - 1}"
                )
            else:
                self.pipeline.ingest_file(filepath, **kwargs)
                source_filename = Path(filepath).name

            elapsed = time.time() - t0

            # Save CKB
            ckb = self.pipeline.ckb
            ckb_metadata = CKBMetadata.from_ckb(
                ckb,
                name=name,
                source_filename=source_filename,
                source_file_hash="",
                page_range=page_range,
                parser_used=parser_used,
                extraction_model=extraction_model,
                ingestion_time_seconds=elapsed,
            )

            ckb_id = self.store.save(ckb, ckb_metadata)

            # Update and save run metadata if configured
            if run_metadata is not None and self.db_session is not None:
                run_metadata.ckb_id = ckb_id

                # TODO: Extract actual metrics from pipeline/validation results
                # For now, populate with basic entity/relation counts
                update_triple_metrics(
                    run_metadata,
                    triples_ingested=len(ckb.relations),
                    triples_passed=len(ckb.relations),  # Placeholder
                    triples_failed=0,  # Placeholder
                    triples_unknown=0,  # Placeholder
                    violations={},  # Placeholder - will be populated by validation flow
                    by_relation={},  # Placeholder - will be populated by validation flow
                )

                complete_run(run_metadata, status="completed")

                # Persist to database
                repo = RunMetadataRepository(self.db_session)
                await repo.save(run_metadata)
                await self.db_session.commit()

                logger.info(f"Run metadata persisted: {run_metadata.run_id}")
                return ckb_id, run_metadata.run_id

            return ckb_id, ""

        except Exception as e:
            if run_metadata is not None and self.db_session is not None:
                complete_run(run_metadata, status="failed")
                run_metadata.metadata_json["error"] = str(e)

                try:
                    repo = RunMetadataRepository(self.db_session)
                    await repo.save(run_metadata)
                    await self.db_session.commit()
                except Exception as db_error:
                    logger.error(f"Failed to save error run metadata: {db_error}")

            raise
