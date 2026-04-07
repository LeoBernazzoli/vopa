"""V14 Services — thin wrappers adding persistence to existing pipelines."""

from vopa.v14.services.ingestion_service import IngestionService
from vopa.v14.services.generation_service import GenerationService

__all__ = ["IngestionService", "GenerationService"]
