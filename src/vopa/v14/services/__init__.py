"""V14 Services — thin wrappers adding persistence to existing pipelines."""

from vopa.v14.services.generation_service import GenerationService
from vopa.v14.services.ingestion_service import IngestionService

__all__ = ["IngestionService", "GenerationService"]
