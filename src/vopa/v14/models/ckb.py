"""V14 CKB Models - Company Knowledge Base data structures."""

from dataclasses import dataclass, field
from datetime import datetime
from uuid import uuid4

from vopa.v14.models.enums import (
    BloomLevel,
    DocumentFormat,
    DocumentStatus,
    HierarchyType,
    PrerequisiteStrength,
    RelationType,
)


@dataclass
class EntityTypeDefinition:
    """A dynamically discovered entity type for a specific domain.

    Produced by EntityTypeDiscoverer, consumed by EntityExtractor.
    Stored in CKB for cross-document consistency.
    """

    name: str = ""  # snake_case, e.g. "movimento_letterario"
    description: str = ""  # what this category includes
    examples: list[str] = field(default_factory=list)  # 2-3 examples
    bloom_default: str = "understand"  # default BloomLevel for this type
    teachability: str = "alta"  # alta/media/bassa
    base_type: str = ""  # inferred from bloom_default (term/concept/procedure/metric/policy)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "description": self.description,
            "examples": list(self.examples),
            "bloom_default": self.bloom_default,
            "teachability": self.teachability,
            "base_type": self.base_type,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EntityTypeDefinition":
        return cls(
            name=data.get("name", ""),
            description=data.get("description", ""),
            examples=data.get("examples", []),
            bloom_default=data.get("bloom_default", "understand"),
            teachability=data.get("teachability", "alta"),
            base_type=data.get("base_type", ""),
        )


@dataclass
class Document:
    """A document in the Company Knowledge Base."""

    id: str = field(default_factory=lambda: str(uuid4()))
    filename: str = ""
    title: str = ""
    upload_date: datetime = field(default_factory=datetime.utcnow)
    uploaded_by: str = ""
    status: DocumentStatus = DocumentStatus.PENDING
    format: DocumentFormat = DocumentFormat.PDF
    language: str = "en"

    # Processing metadata
    parsed_sections_count: int = 0
    extracted_entities_count: int = 0
    processing_duration_ms: int = 0
    last_reprocessed: datetime | None = None

    # Content fingerprint
    content_hash: str = ""
    version_of: str | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "filename": self.filename,
            "title": self.title,
            "upload_date": self.upload_date.isoformat(),
            "uploaded_by": self.uploaded_by,
            "status": self.status.value,
            "format": self.format.value,
            "language": self.language,
            "parsed_sections_count": self.parsed_sections_count,
            "extracted_entities_count": self.extracted_entities_count,
            "processing_duration_ms": self.processing_duration_ms,
            "last_reprocessed": self.last_reprocessed.isoformat()
            if self.last_reprocessed
            else None,
            "content_hash": self.content_hash,
            "version_of": self.version_of,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Document":
        return cls(
            id=data["id"],
            filename=data.get("filename", ""),
            title=data.get("title", ""),
            upload_date=datetime.fromisoformat(data["upload_date"]),
            uploaded_by=data.get("uploaded_by", ""),
            status=DocumentStatus(data.get("status", "pending")),
            format=DocumentFormat(data.get("format", "pdf")),
            language=data.get("language", "en"),
            parsed_sections_count=data.get("parsed_sections_count", 0),
            extracted_entities_count=data.get("extracted_entities_count", 0),
            processing_duration_ms=data.get("processing_duration_ms", 0),
            last_reprocessed=datetime.fromisoformat(data["last_reprocessed"])
            if data.get("last_reprocessed")
            else None,
            content_hash=data.get("content_hash", ""),
            version_of=data.get("version_of"),
        )


@dataclass
class EntitySource:
    """Tracks which document an entity was extracted from."""

    document_id: str = ""
    section: str | None = None
    page: int | None = None
    extraction_date: datetime = field(default_factory=datetime.utcnow)
    raw_text: str = ""

    def to_dict(self) -> dict:
        return {
            "document_id": self.document_id,
            "section": self.section,
            "page": self.page,
            "extraction_date": self.extraction_date.isoformat(),
            "raw_text": self.raw_text,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "EntitySource":
        return cls(
            document_id=data.get("document_id", ""),
            section=data.get("section"),
            page=data.get("page"),
            extraction_date=datetime.fromisoformat(data["extraction_date"])
            if data.get("extraction_date")
            else datetime.utcnow(),
            raw_text=data.get("raw_text", ""),
        )


@dataclass
class Entity:
    """An entity in the CKB, deduplicated across documents."""

    id: str = field(default_factory=lambda: str(uuid4()))
    canonical_name: str = ""
    entity_type: str = (
        "concept"  # Dynamic: any string from EntityTypeDiscoverer or EntityType.value
    )

    # Definition and context
    definition: str = ""
    definition_source: str = ""  # document_id
    winning_source_id: str | None = None  # document that currently wins definition

    # Aliases (cross-language, cross-document)
    aliases: list[str] = field(default_factory=list)

    # Source tracking
    sources: list[EntitySource] = field(default_factory=list)

    # Embedding for similarity search
    embedding: list[float] | None = None  # vector[3072]

    # Metadata
    created_at: datetime = field(default_factory=datetime.utcnow)
    last_updated: datetime = field(default_factory=datetime.utcnow)
    confidence: float = 0.0
    importance_score: float = 0.0  # PageRank

    # WS5 Ontology validation metadata (Phase 1)
    territory: str = "known"  # known, unknown, candidate
    shacl_validated: bool = True  # passed all blocking SHACL constraints
    blocking_violations: list[str] = field(default_factory=list)  # BC* codes
    warning_violations: list[str] = field(default_factory=list)  # WC* codes

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "canonical_name": self.canonical_name,
            "entity_type": self.entity_type,
            "definition": self.definition,
            "definition_source": self.definition_source,
            "winning_source_id": self.winning_source_id,
            "aliases": list(self.aliases),
            "sources": [s.to_dict() for s in self.sources],
            "created_at": self.created_at.isoformat(),
            "last_updated": self.last_updated.isoformat(),
            "confidence": self.confidence,
            "importance_score": self.importance_score,
            "territory": self.territory,
            "shacl_validated": self.shacl_validated,
            "blocking_violations": list(self.blocking_violations),
            "warning_violations": list(self.warning_violations),
            # embedding excluded — heavy, regenerable
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Entity":
        return cls(
            id=data["id"],
            canonical_name=data.get("canonical_name", ""),
            entity_type=data.get("entity_type", "concept"),
            definition=data.get("definition", ""),
            definition_source=data.get("definition_source", ""),
            winning_source_id=data.get("winning_source_id"),
            aliases=data.get("aliases", []),
            sources=[EntitySource.from_dict(s) for s in data.get("sources", [])],
            embedding=None,  # excluded from serialization
            created_at=datetime.fromisoformat(data["created_at"])
            if data.get("created_at")
            else datetime.utcnow(),
            last_updated=datetime.fromisoformat(data["last_updated"])
            if data.get("last_updated")
            else datetime.utcnow(),
            confidence=data.get("confidence", 0.0),
            importance_score=data.get("importance_score", 0.0),
            territory=data.get("territory", "known"),
            shacl_validated=data.get("shacl_validated", True),
            blocking_violations=data.get("blocking_violations", []),
            warning_violations=data.get("warning_violations", []),
        )


@dataclass
class Relation:
    """A relation between two entities in the CKB."""

    id: str = field(default_factory=lambda: str(uuid4()))
    source_entity_id: str = ""
    target_entity_id: str = ""
    relation_type: RelationType = RelationType.RELATED_TO

    # Evidence
    confidence: float = 0.0
    evidence_text: str = ""
    evidence_document_id: str = ""

    # For prerequisite relations
    prerequisite_strength: PrerequisiteStrength | None = None

    # WS5 Ontology validation metadata (Phase 1)
    territory: str = "known"  # known, unknown, candidate
    shacl_validated: bool = True  # passed all blocking SHACL constraints
    blocking_violations: list[str] = field(default_factory=list)  # BC* codes
    warning_violations: list[str] = field(default_factory=list)  # WC* codes

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "source_entity_id": self.source_entity_id,
            "target_entity_id": self.target_entity_id,
            "relation_type": self.relation_type.value,
            "confidence": self.confidence,
            "evidence_text": self.evidence_text,
            "evidence_document_id": self.evidence_document_id,
            "prerequisite_strength": self.prerequisite_strength.value
            if self.prerequisite_strength
            else None,
            "territory": self.territory,
            "shacl_validated": self.shacl_validated,
            "blocking_violations": list(self.blocking_violations),
            "warning_violations": list(self.warning_violations),
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Relation":
        return cls(
            id=data["id"],
            source_entity_id=data.get("source_entity_id", ""),
            target_entity_id=data.get("target_entity_id", ""),
            relation_type=RelationType(data.get("relation_type", "related_to")),
            confidence=data.get("confidence", 0.0),
            evidence_text=data.get("evidence_text", ""),
            evidence_document_id=data.get("evidence_document_id", ""),
            prerequisite_strength=PrerequisiteStrength(data["prerequisite_strength"])
            if data.get("prerequisite_strength")
            else None,
            territory=data.get("territory", "known"),
            shacl_validated=data.get("shacl_validated", True),
            blocking_violations=data.get("blocking_violations", []),
            warning_violations=data.get("warning_violations", []),
        )


@dataclass
class Chunk:
    """A content chunk indexed for retrieval."""

    id: str = field(default_factory=lambda: str(uuid4()))
    document_id: str = ""
    content: str = ""
    section_title: str | None = None
    page: int | None = None

    # Entities present in this chunk
    entity_ids: list[str] = field(default_factory=list)

    # Embedding for semantic search
    embedding: list[float] | None = None  # vector[3072]

    # Metadata for retrieval ranking
    concept_density: float = 0.0
    bloom_level_hint: BloomLevel | None = None

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "document_id": self.document_id,
            "content": self.content,
            "section_title": self.section_title,
            "page": self.page,
            "entity_ids": list(self.entity_ids),
            "concept_density": self.concept_density,
            "bloom_level_hint": self.bloom_level_hint.value if self.bloom_level_hint else None,
            # embedding excluded — heavy, regenerable
        }

    @classmethod
    def from_dict(cls, data: dict) -> "Chunk":
        return cls(
            id=data["id"],
            document_id=data.get("document_id", ""),
            content=data.get("content", ""),
            section_title=data.get("section_title"),
            page=data.get("page"),
            entity_ids=data.get("entity_ids", []),
            embedding=None,  # excluded from serialization
            concept_density=data.get("concept_density", 0.0),
            bloom_level_hint=BloomLevel(data["bloom_level_hint"])
            if data.get("bloom_level_hint")
            else None,
        )


@dataclass
class GlossaryEntry:
    """Auto-generated glossary entry from CKB entities."""

    term: str = ""
    definition: str = ""
    entity_id: str = ""
    related_terms: list[str] = field(default_factory=list)
    usage_example: str | None = None

    def to_dict(self) -> dict:
        return {
            "term": self.term,
            "definition": self.definition,
            "entity_id": self.entity_id,
            "related_terms": list(self.related_terms),
            "usage_example": self.usage_example,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "GlossaryEntry":
        return cls(
            term=data.get("term", ""),
            definition=data.get("definition", ""),
            entity_id=data.get("entity_id", ""),
            related_terms=data.get("related_terms", []),
            usage_example=data.get("usage_example"),
        )


@dataclass
class HierarchyNode:
    """A node in the concept hierarchy tree."""

    entity_id: str = ""
    parent_id: str | None = None
    children_ids: list[str] = field(default_factory=list)
    depth: int = 0
    hierarchy_type: HierarchyType = HierarchyType.TOPIC

    def to_dict(self) -> dict:
        return {
            "entity_id": self.entity_id,
            "parent_id": self.parent_id,
            "children_ids": list(self.children_ids),
            "depth": self.depth,
            "hierarchy_type": self.hierarchy_type.value,
        }

    @classmethod
    def from_dict(cls, data: dict) -> "HierarchyNode":
        return cls(
            entity_id=data.get("entity_id", ""),
            parent_id=data.get("parent_id"),
            children_ids=data.get("children_ids", []),
            depth=data.get("depth", 0),
            hierarchy_type=HierarchyType(data.get("hierarchy_type", "topic")),
        )
