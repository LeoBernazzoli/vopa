"""CKB Metadata - tracks provenance and statistics for a saved CKB."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import TYPE_CHECKING
from uuid import uuid4

if TYPE_CHECKING:
    from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase


def generate_ckb_id() -> str:
    """Generate a short CKB identifier: ckb_ + first 8 chars of UUID4."""
    return f"ckb_{uuid4().hex[:8]}"


@dataclass
class CKBMetadata:
    """Metadata for a persisted CKB."""

    ckb_id: str = ""
    name: str | None = None
    created_at: datetime = field(default_factory=datetime.utcnow)
    pipeline_version: str = "15.1"
    parser_used: str = "pymupdf"
    extraction_model: str = "simple"

    # Source document info
    source_filename: str = ""
    source_file_hash: str = ""
    page_range: str | None = None

    # Statistics
    n_entities: int = 0
    n_relations: int = 0
    n_chunks: int = 0
    n_entity_types: int = 0
    avg_chunk_size: float = 0.0
    ingestion_time_seconds: float = 0.0

    # Entity type summary
    entity_types: dict[str, int] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return {
            "ckb_id": self.ckb_id,
            "name": self.name,
            "created_at": self.created_at.isoformat(),
            "pipeline_version": self.pipeline_version,
            "parser_used": self.parser_used,
            "extraction_model": self.extraction_model,
            "source_filename": self.source_filename,
            "source_file_hash": self.source_file_hash,
            "page_range": self.page_range,
            "n_entities": self.n_entities,
            "n_relations": self.n_relations,
            "n_chunks": self.n_chunks,
            "n_entity_types": self.n_entity_types,
            "avg_chunk_size": self.avg_chunk_size,
            "ingestion_time_seconds": self.ingestion_time_seconds,
            "entity_types": dict(self.entity_types),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "CKBMetadata":
        return cls(
            ckb_id=data["ckb_id"],
            name=data.get("name"),
            created_at=datetime.fromisoformat(data["created_at"])
            if data.get("created_at")
            else datetime.utcnow(),
            pipeline_version=data.get("pipeline_version", "15.1"),
            parser_used=data.get("parser_used", "pymupdf"),
            extraction_model=data.get("extraction_model", "simple"),
            source_filename=data.get("source_filename", ""),
            source_file_hash=data.get("source_file_hash", ""),
            page_range=data.get("page_range"),
            n_entities=data.get("n_entities", 0),
            n_relations=data.get("n_relations", 0),
            n_chunks=data.get("n_chunks", 0),
            n_entity_types=data.get("n_entity_types", 0),
            avg_chunk_size=data.get("avg_chunk_size", 0.0),
            ingestion_time_seconds=data.get("ingestion_time_seconds", 0.0),
            entity_types=data.get("entity_types", {}),
        )

    @classmethod
    def from_ckb(
        cls,
        ckb: "CompanyKnowledgeBase",
        ckb_id: str = "",
        name: str | None = None,
        source_filename: str = "",
        source_file_hash: str = "",
        page_range: str | None = None,
        parser_used: str = "pymupdf",
        extraction_model: str = "simple",
        ingestion_time_seconds: float = 0.0,
    ) -> "CKBMetadata":
        """Build metadata from a live CKB instance."""
        from collections import Counter

        stats = ckb.stats()
        entity_type_counts = Counter(e.entity_type for e in ckb.entities.values())
        chunk_sizes = [len(c.content) for c in ckb.chunks.values()]
        avg_chunk = sum(chunk_sizes) / len(chunk_sizes) if chunk_sizes else 0.0

        return cls(
            ckb_id=ckb_id or generate_ckb_id(),
            name=name,
            source_filename=source_filename,
            source_file_hash=source_file_hash,
            page_range=page_range,
            parser_used=parser_used,
            extraction_model=extraction_model,
            n_entities=stats["entities"],
            n_relations=stats["relations"],
            n_chunks=stats["chunks"],
            n_entity_types=stats["entity_type_definitions"],
            avg_chunk_size=avg_chunk,
            ingestion_time_seconds=ingestion_time_seconds,
            entity_types=dict(entity_type_counts),
        )
