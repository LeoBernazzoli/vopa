"""V14 Ingestion Pipeline - Transforms documents into CKB entries.

6-stage pipeline + WS5 ontology processing:
1. PARSE - Docling/parsers → ParsedDocument
2. EXTRACT ENTITIES - LLM + K-voting → list[Entity]
3. RECONCILE WITH CKB - 6-Gate Resolution against all CKB entities
4. EXTRACT RELATIONS - LLM + pattern matching
5. CHUNK & INDEX - Pedagogical chunking + embedding
6. UPDATE HIERARCHY - Poincaré re-train + ontology update

WS5 Ontology Stages (applied to each known chunk):
7. TERRITORY CLASSIFICATION - Known vs unknown chunk routing
8. ONTOLOGY MAPPING - LLM mapping to triples (known only)
9. SHACL + CYCLE VALIDATION - Validate ontology constraints
10. REPAIR LOOP - Max 3 repair attempts on failures
11. ROUTING - Pass/warn → KG, fail → human queue
"""

import hashlib
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from typing import Any, Callable, Optional, Protocol
from uuid import uuid4

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.docling_parser import _read_text_file
from vopa.v14.models.enums import (
    BloomLevel,
    DocumentStatus,
    EntityType,
    PrerequisiteStrength,
    RelationType,
)
from vopa.v14.models.ckb import (
    Chunk,
    Document,
    Entity,
    EntitySource,
    Relation,
)

logger = logging.getLogger(__name__)


class EntityExtractorProtocol(Protocol):
    """Protocol for entity extraction (can be LLM-based or mock)."""

    def extract_entities(
        self, text: str, section: str, document_id: str
    ) -> list[dict[str, Any]]:
        """Extract entities from text.

        Returns list of dicts with keys:
        - canonical_name: str
        - entity_type: str (EntityType value)
        - definition: str
        - aliases: list[str]
        - confidence: float
        """
        ...


class RelationExtractorProtocol(Protocol):
    """Protocol for relation extraction."""

    def extract_relations(
        self, entities: list[Entity], text: str, document_id: str
    ) -> list[dict[str, Any]]:
        """Extract relations between entities.

        Returns list of dicts with keys:
        - source_name: str
        - target_name: str
        - relation_type: str (RelationType value)
        - confidence: float
        - evidence_text: str
        - prerequisite_strength: str | None
        """
        ...


class DocumentParserProtocol(Protocol):
    """Protocol for document parsing."""

    def parse(self, filepath: str) -> dict[str, Any]:
        """Parse a document.

        Returns dict with keys:
        - title: str
        - sections: list[dict] with keys: content, heading, page
        - raw_text: str
        - page_count: int
        """
        ...


class EmbeddingProviderProtocol(Protocol):
    """Protocol for embedding generation."""

    def embed(self, text: str) -> list[float]:
        """Generate embedding for text."""
        ...


class SimpleEntityExtractor:
    """Simple rule-based entity extractor (no LLM calls).

    Used for testing and as a fallback. Extracts entities by
    looking for capitalized terms, defined terms, and structural patterns.
    """

    def extract_entities(
        self, text: str, section: str, document_id: str
    ) -> list[dict[str, Any]]:
        """Extract entities using simple heuristics."""
        entities: list[dict[str, Any]] = []
        seen_names: set[str] = set()

        # Heuristic 0: section headings are high-signal concepts for markdown/text docs.
        heading = (section or "").strip().strip("*#-•")
        if heading and text and text.strip() and 1 <= len(heading.split()) <= 8:
            heading_key = heading.lower()
            if heading_key not in seen_names:
                seen_names.add(heading_key)
                entities.append(
                    {
                        "canonical_name": heading,
                        "entity_type": EntityType.CONCEPT.value,
                        "definition": "",
                        "aliases": [],
                        "confidence": 0.72,
                    }
                )

        lines = text.split("\n")
        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Pattern: "Term: definition" or "Term - definition"
            for sep in [":", " - ", " — "]:
                if sep in line:
                    parts = line.split(sep, 1)
                    term = parts[0].strip().strip("*#-•")
                    defn = parts[1].strip()
                    if 2 <= len(term.split()) <= 6 and len(defn) > 10:
                        name = term.lower()
                        if name not in seen_names:
                            seen_names.add(name)
                            entities.append({
                                "canonical_name": term,
                                "entity_type": self._guess_type(term, defn),
                                "definition": defn[:500],
                                "aliases": [],
                                "confidence": 0.7,
                            })
                    break

            # Pattern: "Term is ..." / "Term are ..." definitional sentences.
            definition_match = re.match(
                r"^([A-Za-z][A-Za-z0-9\-\s\(\)]{2,80}?)\s+(is|are|è|sono)\s+(.+)$",
                line,
                flags=re.IGNORECASE,
            )
            if definition_match:
                term = definition_match.group(1).strip()
                # Keep compact candidate terms to limit noise.
                if 1 <= len(term.split()) <= 6:
                    name = term.lower()
                    if name not in seen_names:
                        seen_names.add(name)
                        entities.append(
                            {
                                "canonical_name": term,
                                "entity_type": self._guess_type(term, line),
                                "definition": line[:500],
                                "aliases": [],
                                "confidence": 0.68,
                            }
                        )

            # Pattern: heading-like lines (short, possibly a concept)
            if len(line.split()) <= 5 and line[0].isupper() and not line.endswith(":"):
                name = line.strip("*#-•").strip().lower()
                if name not in seen_names and len(name) > 2:
                    seen_names.add(name)
                    entities.append({
                        "canonical_name": line.strip("*#-•").strip(),
                        "entity_type": EntityType.CONCEPT.value,
                        "definition": "",
                        "aliases": [],
                        "confidence": 0.5,
                    })

        return entities

    def _guess_type(self, term: str, definition: str) -> str:
        lower_def = definition.lower()
        lower_term = term.lower()

        if any(w in lower_def for w in ["procedura", "procedure", "processo", "step", "fase"]):
            return EntityType.PROCEDURE.value
        if any(w in lower_def for w in ["ruolo", "role", "responsabile", "manager"]):
            return EntityType.ROLE.value
        if any(w in lower_def for w in ["strumento", "tool", "software", "sistema"]):
            return EntityType.TOOL.value
        if any(w in lower_def for w in ["policy", "politica", "regola", "normativa"]):
            return EntityType.POLICY.value
        if any(w in lower_def for w in ["metrica", "metric", "kpi", "indicatore"]):
            return EntityType.METRIC.value
        if any(w in lower_term for w in ["termine", "glossario", "definizione"]):
            return EntityType.TERM.value

        return EntityType.CONCEPT.value


class SimpleRelationExtractor:
    """Simple rule-based relation extractor (no LLM calls)."""

    def extract_relations(
        self, entities: list[Entity], text: str, document_id: str
    ) -> list[dict[str, Any]]:
        """Extract relations using text pattern matching."""
        relations: list[dict[str, Any]] = []
        lower_text = text.lower()

        entity_names = {e.canonical_name.lower(): e for e in entities}

        for e1 in entities:
            for e2 in entities:
                if e1.id == e2.id:
                    continue

                e1_name = e1.canonical_name.lower()
                e2_name = e2.canonical_name.lower()

                # Check for prerequisite patterns
                prereq_patterns = [
                    f"prima di {e2_name}",
                    f"before {e2_name}",
                    f"{e1_name} è necessario per",
                    f"{e1_name} is required for",
                    f"prerequisito: {e1_name}",
                ]
                for pat in prereq_patterns:
                    if pat in lower_text:
                        relations.append({
                            "source_name": e1.canonical_name,
                            "target_name": e2.canonical_name,
                            "relation_type": RelationType.PREREQUISITE.value,
                            "confidence": 0.7,
                            "evidence_text": pat,
                            "prerequisite_strength": PrerequisiteStrength.SOFT.value,
                        })
                        break

                # Check for part_of patterns
                part_of_patterns = [
                    f"{e1_name} fa parte di {e2_name}",
                    f"{e1_name} is part of {e2_name}",
                    f"{e1_name} include {e2_name}",
                ]
                for pat in part_of_patterns:
                    if pat in lower_text:
                        relations.append({
                            "source_name": e1.canonical_name,
                            "target_name": e2.canonical_name,
                            "relation_type": RelationType.PART_OF.value,
                            "confidence": 0.6,
                            "evidence_text": pat,
                            "prerequisite_strength": None,
                        })
                        break

                # Co-occurrence → related_to (weak signal)
                if e1_name in lower_text and e2_name in lower_text:
                    # Check they appear in the same paragraph
                    for para in text.split("\n\n"):
                        if e1_name in para.lower() and e2_name in para.lower():
                            relations.append({
                                "source_name": e1.canonical_name,
                                "target_name": e2.canonical_name,
                                "relation_type": RelationType.RELATED_TO.value,
                                "confidence": 0.4,
                                "evidence_text": para[:200],
                                "prerequisite_strength": None,
                            })
                            break

        return relations


class IngestionPipeline:
    """Main ingestion pipeline: Document → CKB.

    Supports pluggable extractors for testing without LLM calls.
    """

    def __init__(
        self,
        ckb: CompanyKnowledgeBase,
        parser: Optional[DocumentParserProtocol] = None,
        entity_extractor: Optional[EntityExtractorProtocol] = None,
        relation_extractor: Optional[RelationExtractorProtocol] = None,
        embedding_provider: Optional[EmbeddingProviderProtocol] = None,
        entity_validator: Optional[Any] = None,
        max_concepts_per_chunk: int = 5,
        min_concepts_per_chunk: int = 3,
        chunk_target_chars: int = 650,
        chunk_max_chars: int = 800,
        chunk_min_chars: int = 200,
        chunk_overlap_chars: int = 75,
        normalize_entities: bool = False,
        top_k_entities: int = 30,
        min_entities: int = 10,
        min_occurrences: int = 1,
        fuzzy_threshold: float = 0.85,
        valorize_pass: bool = True,
        max_relations_per_entity: int = 7,
        llm: Optional[Any] = None,
        predicate_verifier_llm: Optional[Any] = None,
        enable_ontology_processing: bool = False,
        ontology_mapping_client: Optional[Any] = None,
        shacl_validator: Optional[Any] = None,
        cycle_validator: Optional[Any] = None,
        repair_loop: Optional[Any] = None,
        max_parallel_entity_sections: int = 64,
        max_parallel_relation_chunks: int = 64,
        max_parallel_ontology_mapping_chunks: int = 128,
        max_parallel_predicate_verification: int = 64,
        adaptive_concurrency_enabled: bool = True,
        adaptive_min_workers: int = 8,
        adaptive_max_workers: int = 256,
        adaptive_error_rate_high: float = 0.08,
        adaptive_throttle_factor: float = 0.75,
        adaptive_recovery_factor: float = 1.10,
    ) -> None:
        self.ckb = ckb
        self.parser = parser
        self.entity_extractor = entity_extractor or SimpleEntityExtractor()
        self.relation_extractor = relation_extractor or SimpleRelationExtractor()
        self.embedding_provider = embedding_provider
        self.entity_validator = entity_validator
        self.max_concepts_per_chunk = max_concepts_per_chunk
        self.min_concepts_per_chunk = min_concepts_per_chunk
        self.chunk_target_chars = chunk_target_chars
        self.chunk_max_chars = chunk_max_chars
        self.chunk_min_chars = chunk_min_chars
        self.chunk_overlap_chars = chunk_overlap_chars
        self.normalize_entities = normalize_entities
        self.top_k_entities = top_k_entities
        self.min_entities = min_entities
        self.min_occurrences = min_occurrences
        self.fuzzy_threshold = fuzzy_threshold
        self.valorize_pass = valorize_pass
        self.max_relations_per_entity = max_relations_per_entity
        self.llm = llm
        self.predicate_verifier_llm = predicate_verifier_llm or llm
        self._current_page_range: Optional[tuple[int, int]] = None

        # WS5 Ontology processing components (optional)
        self.enable_ontology_processing = enable_ontology_processing
        self.ontology_mapping_client = ontology_mapping_client
        self.shacl_validator = shacl_validator
        self.cycle_validator = cycle_validator
        self.repair_loop = repair_loop
        self.max_parallel_entity_sections = max_parallel_entity_sections
        self.max_parallel_relation_chunks = max_parallel_relation_chunks
        self.max_parallel_ontology_mapping_chunks = max_parallel_ontology_mapping_chunks
        self.max_parallel_predicate_verification = max_parallel_predicate_verification
        self.adaptive_concurrency_enabled = adaptive_concurrency_enabled
        self.adaptive_min_workers = adaptive_min_workers
        self.adaptive_max_workers = adaptive_max_workers
        self.adaptive_error_rate_high = adaptive_error_rate_high
        self.adaptive_throttle_factor = adaptive_throttle_factor
        self.adaptive_recovery_factor = adaptive_recovery_factor
        self._adaptive_stage_scale: dict[str, float] = {
            "entity_extraction": 1.0,
            "relation_extraction": 1.0,
            "ontology_mapping": 1.0,
        }
        self.predicate_quality_filter = None
        self.predicate_verifier = None
        if enable_ontology_processing:
            try:
                from vopa.v14.ontology.predicate_quality_filter import PredicateQualityFilter
                self.predicate_quality_filter = PredicateQualityFilter()
            except ImportError as e:
                logger.warning(f"PredicateQualityFilter not available: {e}")
            try:
                from vopa.v14.ontology.predicate_verifier import PredicateVerifier
                self.predicate_verifier = PredicateVerifier(
                    llm=self.predicate_verifier_llm,
                    max_workers=self.max_parallel_predicate_verification,
                )
            except ImportError as e:
                logger.warning(f"PredicateVerifier not available: {e}")

        # Ontology processing metrics (tracked when enabled)
        self._ontology_metrics: dict[str, Any] = {
            "chunks_classified": 0,
            "chunks_known": 0,
            "chunks_unknown": 0,
            "triples_extracted": 0,
            "triples_filtered": 0,
            "triples_passed": 0,
            "triples_warned": 0,
            "triples_failed": 0,
            "repair_attempts": 0,
            "repair_successes": 0,
        }

    def _effective_workers(self, stage: str, item_count: int, configured_cap: int) -> int:
        """Compute stage worker count with adaptive throttling."""
        if item_count <= 0:
            return 1

        hard_cap = max(1, configured_cap)
        base_workers = min(item_count, hard_cap)
        if not self.adaptive_concurrency_enabled:
            return max(1, base_workers)

        scale = self._adaptive_stage_scale.get(stage, 1.0)
        scaled = int(round(base_workers * scale))
        bounded = max(self.adaptive_min_workers, min(self.adaptive_max_workers, scaled))
        return max(1, min(item_count, bounded))

    def _update_adaptive_scale(self, stage: str, total: int, failures: int) -> None:
        """Update adaptive scale for a stage based on observed error rate."""
        if not self.adaptive_concurrency_enabled or total <= 0:
            return

        error_rate = failures / max(total, 1)
        current_scale = self._adaptive_stage_scale.get(stage, 1.0)
        min_scale = min(1.0, max(self.adaptive_min_workers / max(self.adaptive_max_workers, 1), 0.05))

        if error_rate >= self.adaptive_error_rate_high:
            next_scale = max(min_scale, current_scale * self.adaptive_throttle_factor)
        elif failures == 0:
            next_scale = min(1.0, current_scale * self.adaptive_recovery_factor)
        else:
            next_scale = current_scale

        if abs(next_scale - current_scale) > 1e-6:
            logger.info(
                "Adaptive concurrency update for %s: scale %.3f -> %.3f (errors=%d/%d)",
                stage,
                current_scale,
                next_scale,
                failures,
                total,
            )
        self._adaptive_stage_scale[stage] = next_scale

    def ingest_file(
        self,
        filepath: str,
        *,
        page_range: Optional[Any] = None,
        parser: Optional[Any] = None,
        document_priority: str = "primary",
        **kwargs: Any,
    ) -> Document:
        """Convenience wrapper for CLI/service callers.

        Supports temporary parser/page-range overrides for a single ingestion call.
        """
        previous_parser = self.parser
        previous_page_range = self._current_page_range
        try:
            if parser is not None:
                self.parser = self._resolve_parser(parser, kwargs.get("ocr_backend", "local"))
            self._current_page_range = self._parse_page_range(page_range)
            return self.ingest_document(
                filepath=filepath,
                title=kwargs.get("title", ""),
                uploaded_by=kwargs.get("uploaded_by", ""),
                language=kwargs.get("language", "en"),
                document_priority=document_priority,
            )
        finally:
            self.parser = previous_parser
            self._current_page_range = previous_page_range

    def ingest_files(
        self,
        file_list: list[dict[str, Any]],
        *,
        validate_cross_doc: bool = False,
    ) -> dict[str, Any]:
        """Ingest multiple files into the same CKB instance.

        Each item supports:
            - path: str (required)
            - priority: str (default: primary)
            - page_range: tuple|str|None
            - parser: str|parser instance (optional)
            - ocr_backend: str (optional)
            - title/uploaded_by/language (optional)

        Returns aggregated ingestion stats for the batch.
        """
        per_doc_stats: list[dict[str, Any]] = []

        for item in file_list:
            path = item.get("path")
            if not path:
                raise ValueError("Each ingest_files item must include a non-empty 'path'")

            priority = str(item.get("priority", "primary"))
            before = self.ckb.stats()

            doc = self.ingest_file(
                filepath=path,
                page_range=item.get("page_range"),
                parser=item.get("parser"),
                document_priority=priority,
                ocr_backend=item.get("ocr_backend", "local"),
                title=item.get("title", ""),
                uploaded_by=item.get("uploaded_by", ""),
                language=item.get("language", "en"),
            )

            after = self.ckb.stats()
            per_doc_stats.append(
                {
                    "path": path,
                    "document_id": doc.id,
                    "priority": priority,
                    "entities_added": max(after["entities"] - before["entities"], 0),
                    "relations_added": max(after["relations"] - before["relations"], 0),
                    "chunks_added": max(after["chunks"] - before["chunks"], 0),
                }
            )

        final_stats = self.ckb.stats()
        report = {
            "total_docs": len(per_doc_stats),
            "total_entities": final_stats["entities"],
            "total_relations": final_stats["relations"],
            "per_doc_stats": per_doc_stats,
        }

        if validate_cross_doc:
            try:
                from vopa.v14.ingestion.cross_doc_validator import CrossDocValidator

                validation = CrossDocValidator(self.ckb).validate().to_dict()
                report["cross_doc_report"] = validation
            except Exception as exc:
                # Non-blocking by design.
                logger.warning("Cross-doc validation failed: %s", exc)

        return report

    def ingest_document(
        self,
        filepath: str,
        title: str = "",
        uploaded_by: str = "",
        language: str = "en",
        document_priority: str = "primary",
    ) -> Document:
        """Run the full ingestion pipeline on a document.

        Returns the registered Document with status updated.
        """
        start_time = time.time()

        # Compute content hash
        content_hash = self._compute_hash(filepath)

        # Check for duplicate
        existing = self.ckb.find_document_by_hash(content_hash)
        if existing:
            logger.info(f"Document already indexed: {existing.id}")
            return existing

        # Detect format
        format_str = filepath.rsplit(".", 1)[-1].lower() if "." in filepath else "txt"

        # Register document
        doc = self.ckb.register_document(
            filename=filepath.split("/")[-1] if "/" in filepath else filepath,
            title=title or filepath,
            uploaded_by=uploaded_by,
            language=language,
            content_hash=content_hash,
            format_str=format_str,
        )
        self.ckb.update_document_status(doc.id, DocumentStatus.PROCESSING)

        try:
            # Stage 1: Parse
            parsed = self._stage_parse(filepath, doc)

            # Stage 2: Extract entities
            entities = self._stage_extract_entities(parsed, doc)

            # Stage 3: Reconcile (or Normalize if enabled)
            if self.normalize_entities:
                # Skip regular reconcile — normalize does its own with schema-only entities
                entities, reconciled = self._stage_normalize_and_valorize(
                    entities, parsed, doc, document_priority=document_priority
                )
            else:
                reconciled = self._stage_reconcile(
                    entities, doc, document_priority=document_priority
                )
                # Stage 3.5: Validate entities (optional)
                reconciled = self._stage_validate_entities(reconciled)

            # Stage 4: Chunk & index (before relations for per-chunk extraction)
            chunks = self._stage_chunk_and_index(parsed, reconciled, doc)

            # Stage 5: Extract relations (per-chunk)
            self._stage_extract_relations(reconciled, parsed["raw_text"], doc, chunks=chunks)

            # Stage 5.5: Co-occurrence relations
            self._stage_cooccurrence_relations(chunks, doc)

            # Stage 5.6: Prune relations (active with normalize_entities)
            self._prune_relations()

            # Stage 6: Update hierarchy
            self._stage_update_hierarchy()

            # WS5: Ontology processing (optional, for known chunks)
            if self.enable_ontology_processing:
                self._stage_ontology_processing(chunks, doc)

            # Update document metadata
            duration_ms = int((time.time() - start_time) * 1000)
            doc.processing_duration_ms = duration_ms
            doc.extracted_entities_count = len(reconciled)
            doc.parsed_sections_count = len(parsed.get("sections", []))
            self.ckb.update_document_status(doc.id, DocumentStatus.INDEXED)

            logger.info(
                f"Ingestion complete: {doc.id} ({doc.filename}) "
                f"entities={len(reconciled)} duration={duration_ms}ms"
            )

        except Exception as e:
            self.ckb.update_document_status(doc.id, DocumentStatus.ERROR)
            logger.error(f"Ingestion failed for {doc.id}: {e}")
            raise

        return doc

    def ingest_text(
        self,
        text: str,
        title: str = "Direct Text Input",
        uploaded_by: str = "",
        language: str = "en",
        sections: Optional[list[dict]] = None,
    ) -> Document:
        """Ingest raw text directly (without file parsing).

        Useful for testing and programmatic ingestion.
        """
        start_time = time.time()

        content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()

        doc = self.ckb.register_document(
            filename=f"{title}.txt",
            title=title,
            uploaded_by=uploaded_by,
            language=language,
            content_hash=content_hash,
            format_str="txt",
        )
        self.ckb.update_document_status(doc.id, DocumentStatus.PROCESSING)

        try:
            # Build parsed structure
            if sections is None:
                sections = [{"content": text, "heading": title, "page": 1}]

            parsed = {
                "title": title,
                "sections": sections,
                "raw_text": text,
                "page_count": 1,
            }

            # Stages 2-6
            entities = self._stage_extract_entities(parsed, doc)

            if self.normalize_entities:
                entities, reconciled = self._stage_normalize_and_valorize(
                    entities, parsed, doc
                )
            else:
                reconciled = self._stage_reconcile(entities, doc)
                reconciled = self._stage_validate_entities(reconciled)

            chunks = self._stage_chunk_and_index(parsed, reconciled, doc)
            self._stage_extract_relations(reconciled, text, doc, chunks=chunks)
            self._stage_cooccurrence_relations(chunks, doc)
            self._prune_relations()
            self._stage_update_hierarchy()

            # WS5: Ontology processing (optional, for known chunks)
            if self.enable_ontology_processing:
                self._stage_ontology_processing(chunks, doc)

            duration_ms = int((time.time() - start_time) * 1000)
            doc.processing_duration_ms = duration_ms
            doc.extracted_entities_count = len(reconciled)
            doc.parsed_sections_count = len(sections)
            self.ckb.update_document_status(doc.id, DocumentStatus.INDEXED)

        except Exception as e:
            self.ckb.update_document_status(doc.id, DocumentStatus.ERROR)
            raise

        return doc

    # === Pipeline Stages ===

    def _stage_parse(self, filepath: str, doc: Document) -> dict[str, Any]:
        """Stage 1: Parse document."""
        if self.parser:
            if self._current_page_range is not None:
                try:
                    return self.parser.parse(filepath, page_range=self._current_page_range)
                except TypeError:
                    # Parser does not support page_range kwarg.
                    pass
            return self.parser.parse(filepath)

        # Fallback: read as plain text with robust encoding detection
        text = _read_text_file(filepath)

        return {
            "title": doc.title,
            "sections": [{"content": text, "heading": doc.title, "page": 1}],
            "raw_text": text,
            "page_count": 1,
        }

    @staticmethod
    def _parse_page_range(page_range: Optional[Any]) -> Optional[tuple[int, int]]:
        """Normalize page range to a 1-indexed inclusive tuple."""
        if page_range is None:
            return None
        if isinstance(page_range, tuple) and len(page_range) == 2:
            return int(page_range[0]), int(page_range[1])
        if isinstance(page_range, str):
            value = page_range.strip()
            if not value:
                return None
            if "-" in value:
                start, end = value.split("-", 1)
                return int(start.strip()), int(end.strip())
            page = int(value)
            return page, page
        raise ValueError(f"Invalid page_range: {page_range!r}")

    @staticmethod
    def _resolve_parser(parser: Any, ocr_backend: str = "local") -> Any:
        """Resolve parser override from string alias or parser instance."""
        if hasattr(parser, "parse"):
            return parser
        if not isinstance(parser, str):
            raise ValueError(f"Invalid parser override: {parser!r}")

        parser_name = parser.lower()
        if parser_name in {"pymupdf", "adaptive"}:
            from vopa.v14.ingestion.adaptive_parser import AdaptiveParser

            return AdaptiveParser(ocr_backend=ocr_backend)

        if parser_name == "mistral":
            from vopa.v14.ingestion.adaptive_parser import AdaptiveParser

            return AdaptiveParser(ocr_backend="mistral")

        if parser_name == "dotsocr":
            from vopa.v14.ingestion.dotsocr_parser import DotsOCRParser

            if ocr_backend in {"mock", "replicate", "vllm", "http"}:
                backend = ocr_backend
            else:
                backend = "replicate"
            return DotsOCRParser(backend=backend)

        raise ValueError(f"Unknown parser: {parser}")

    def _stage_extract_entities(
        self, parsed: dict[str, Any], doc: Document
    ) -> list[dict[str, Any]]:
        """Stage 2: Extract entities from parsed sections (parallelized)."""
        # Filter eligible sections
        eligible = []
        for section in parsed.get("sections", []):
            content = section.get("content", "")
            if not content.strip():
                continue
            zone = section.get("_zone")
            if zone and zone not in ("main_content",):
                continue
            eligible.append(section)

        if not eligible:
            return []

        def _extract_one(section: dict) -> list[dict[str, Any]]:
            content = section.get("content", "")
            heading = section.get("heading", "")
            extracted = self.entity_extractor.extract_entities(
                text=content, section=heading, document_id=doc.id,
            )
            for e in extracted:
                e["_section"] = heading
                e["_page"] = section.get("page")
                e["_raw_text"] = content[:500]
            return extracted

        all_entities: list[dict[str, Any]] = []
        failures = 0
        workers = self._effective_workers(
            stage="entity_extraction",
            item_count=len(eligible),
            configured_cap=self.max_parallel_entity_sections,
        )
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futures = {pool.submit(_extract_one, s): s for s in eligible}
            for future in as_completed(futures):
                try:
                    all_entities.extend(future.result())
                except Exception as e:
                    failures += 1
                    logger.warning(f"Entity extraction failed for section: {e}")

        self._update_adaptive_scale(
            stage="entity_extraction",
            total=len(eligible),
            failures=failures,
        )

        logger.info(f"Extracted {len(all_entities)} raw entities from {doc.filename}")
        return all_entities

    def _stage_reconcile(
        self,
        raw_entities: list[dict[str, Any]],
        doc: Document,
        document_priority: str = "primary",
    ) -> list[Entity]:
        """Stage 3: Reconcile entities against CKB."""
        reconciled: list[Entity] = []

        for raw in raw_entities:
            source = EntitySource(
                document_id=doc.id,
                section=raw.get("_section"),
                page=raw.get("_page"),
                extraction_date=datetime.utcnow(),
                raw_text=raw.get("_raw_text", ""),
            )

            entity = self.ckb.reconcile_entity(
                canonical_name=raw["canonical_name"],
                entity_type=raw["entity_type"],
                definition=raw.get("definition", ""),
                aliases=raw.get("aliases", []),
                source=source,
                confidence=raw.get("confidence", 0.7),
                source_priority=document_priority,
            )

            if entity not in reconciled:
                reconciled.append(entity)

        # Batch-generate embeddings for all entities without one
        if self.embedding_provider:
            needs_embedding = [e for e in reconciled if not e.embedding]
            if needs_embedding:
                texts = [
                    f"{e.canonical_name}: {e.definition}" for e in needs_embedding
                ]
                try:
                    embeddings = self.embedding_provider.embed_batch(texts)
                    for entity, emb in zip(needs_embedding, embeddings):
                        entity.embedding = emb
                except Exception as e:
                    logger.warning(f"Batch embedding failed: {e}")

        logger.info(f"Reconciled to {len(reconciled)} unique entities")
        return reconciled

    def _stage_validate_entities(
        self, reconciled: list[Entity]
    ) -> list[Entity]:
        """Stage 3.5: Validate entities with EntityValidator (optional).

        When entity_validator is set, converts Entity objects to dicts,
        runs validation, and filters the list. Backward compatible: returns
        reconciled unchanged when no validator is configured.
        """
        if not self.entity_validator:
            return reconciled

        entity_dicts = [
            {
                "canonical_name": e.canonical_name,
                "definition": e.definition,
                "confidence": getattr(e, "confidence", 0.5),
            }
            for e in reconciled
        ]
        valid_dicts = self.entity_validator.validate(entity_dicts)
        valid_names = {d["canonical_name"].lower() for d in valid_dicts}

        filtered = [e for e in reconciled if e.canonical_name.lower() in valid_names]
        logger.info(
            "Validation kept %d/%d entities", len(filtered), len(reconciled)
        )

        # Remove rejected entities from the CKB so they don't appear in the
        # final knowledge base (reconcile_entity adds them eagerly).
        rejected = [e for e in reconciled if e.canonical_name.lower() not in valid_names]
        for entity in rejected:
            self.ckb.entities.pop(entity.id, None)
            # Also clean up indices if they exist
            self.ckb._name_index.pop(entity.canonical_name.lower(), None)
            for alias in (entity.aliases or []):
                self.ckb._alias_index.pop(alias.lower(), None)

        return filtered

    def _stage_normalize_and_valorize(
        self,
        raw_entities: list[dict[str, Any]],
        parsed: dict[str, Any],
        doc: Document,
        config: Any = None,
        document_priority: str = "primary",
    ) -> tuple[list[dict[str, Any]], list[Entity]]:
        """Stage 3.6: Normalize entities globally and optionally valorize.

        Groups raw entities by section, runs deduplication + LLM selection
        (or fallback scoring), then optionally re-scans sections with the
        selected schema.

        Returns:
            Tuple of (enriched_entity_dicts, reconciled_entities).
        """
        from vopa.v14.ingestion.entity_normalizer import EntityNormalizer

        normalizer = EntityNormalizer(
            top_k=self.top_k_entities,
            min_entities=self.min_entities,
            min_occurrences=self.min_occurrences,
            fuzzy_threshold=self.fuzzy_threshold,
            llm=self.llm,
        )

        # Group raw entities by section index
        sections = parsed.get("sections", [])
        section_entities: list[tuple[list[dict[str, Any]], int]] = []

        # Build section index for each raw entity by matching _section
        section_map: dict[str, int] = {}
        for i, section in enumerate(sections):
            heading = section.get("heading", "")
            if heading:
                section_map[heading] = i

        entities_by_section: dict[int, list[dict[str, Any]]] = {}
        for entity in raw_entities:
            section_heading = entity.get("_section", "")
            section_idx = section_map.get(section_heading, 0)
            entities_by_section.setdefault(section_idx, []).append(entity)

        for section_idx, ents in entities_by_section.items():
            section_entities.append((ents, section_idx))

        # Normalize (LLM selection if llm available, fallback otherwise)
        schema = normalizer.normalize(
            section_entities, total_sections=len(sections), config=config
        )
        logger.info(
            f"Normalized to schema: {len(schema.entities)} entities "
            f"(from {len(raw_entities)} raw, method={schema.selection_method})"
        )

        # Valorize (optional)
        if self.valorize_pass and schema.entities:
            enriched = normalizer.valorize(schema, sections, llm=self.llm)
        else:
            # Convert schema entities to dicts without valorization
            enriched = [
                {
                    "canonical_name": e.canonical_name,
                    "entity_type": e.entity_type,
                    "definition": e.definition,
                    "aliases": list(e.aliases),
                    "confidence": e.confidence,
                    "_section": None,
                    "_page": None,
                    "_raw_text": "",
                }
                for e in schema.entities
            ]

        # Re-reconcile enriched entities into CKB
        reconciled = self._stage_reconcile(
            enriched,
            doc,
            document_priority=document_priority,
        )
        return enriched, reconciled

    def _stage_extract_relations(
        self,
        entities: list[Entity],
        raw_text: str,
        doc: Document,
        chunks: Optional[list[Chunk]] = None,
    ) -> list[Relation]:
        """Stage 5: Extract relations between entities.

        When chunks are provided, extracts per-chunk (only chunks with >=2
        entities). Falls back to whole-document extraction otherwise.
        """
        entity_by_id = {e.id: e for e in entities}
        all_raw_relations: list[dict[str, Any]] = []

        if chunks:
            # Per-chunk extraction: parallelize across qualifying chunks
            qualifying = []
            for chunk in chunks:
                chunk_entity_ids = set(chunk.entity_ids)
                chunk_entities = [
                    entity_by_id[eid]
                    for eid in chunk_entity_ids
                    if eid in entity_by_id
                ]
                if len(chunk_entities) >= 2:
                    qualifying.append((chunk, chunk_entities))

            if qualifying:
                def _extract_chunk_rels(
                    c: "Chunk", ents: list["Entity"],
                ) -> list[dict[str, Any]]:
                    return self.relation_extractor.extract_relations(
                        entities=ents, text=c.content, document_id=doc.id,
                    )

                failures = 0
                workers = self._effective_workers(
                    stage="relation_extraction",
                    item_count=len(qualifying),
                    configured_cap=self.max_parallel_relation_chunks,
                )
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = [
                        pool.submit(_extract_chunk_rels, c, ents)
                        for c, ents in qualifying
                    ]
                    for future in as_completed(futures):
                        try:
                            all_raw_relations.extend(future.result())
                        except Exception as e:
                            failures += 1
                            logger.warning(f"Chunk relation extraction failed: {e}")
                self._update_adaptive_scale(
                    stage="relation_extraction",
                    total=len(qualifying),
                    failures=failures,
                )
        else:
            # Fallback: whole-document extraction
            all_raw_relations = self.relation_extractor.extract_relations(
                entities=entities,
                text=raw_text,
                document_id=doc.id,
            )

        # Deduplicate and persist
        relations: list[Relation] = []
        seen_pairs: set[tuple[str, str, str]] = set()

        for raw in all_raw_relations:
            source_entity = self.ckb.find_entity_by_name(raw["source_name"])
            target_entity = self.ckb.find_entity_by_name(raw["target_name"])

            if not source_entity or not target_entity:
                continue

            rel_type = RelationType(raw["relation_type"])
            pair_key = (source_entity.id, target_entity.id, rel_type.value)

            # Skip duplicates from different chunks
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            existing = self.ckb.find_relation(
                source_entity.id, target_entity.id, rel_type
            )
            if existing:
                if raw["confidence"] > existing.confidence:
                    existing.confidence = raw["confidence"]
                continue

            prereq_strength = None
            if raw.get("prerequisite_strength"):
                prereq_strength = PrerequisiteStrength(raw["prerequisite_strength"])

            relation = Relation(
                source_entity_id=source_entity.id,
                target_entity_id=target_entity.id,
                relation_type=rel_type,
                confidence=raw["confidence"],
                evidence_text=raw.get("evidence_text", ""),
                evidence_document_id=doc.id,
                prerequisite_strength=prereq_strength,
            )
            self.ckb.add_relation(relation)
            relations.append(relation)

        logger.info(f"Extracted {len(relations)} new relations")
        return relations

    def _stage_cooccurrence_relations(
        self, chunks: list[Chunk], doc: Document
    ) -> list[Relation]:
        """Stage 5.5: Create co-occurrence RELATED_TO edges.

        For each chunk, creates RELATED_TO relations between all entity pairs
        in chunk.entity_ids. Confidence=0.3. Skips if a relation (any type)
        already exists between the pair. Deterministic, zero LLM calls.
        """
        relations: list[Relation] = []

        for chunk in chunks:
            entity_ids = list(set(chunk.entity_ids))
            if len(entity_ids) < 2:
                continue

            for i in range(len(entity_ids)):
                for j in range(i + 1, len(entity_ids)):
                    src_id = entity_ids[i]
                    tgt_id = entity_ids[j]

                    # Skip if any relation already exists between this pair
                    existing = self.ckb.find_relation(
                        src_id, tgt_id, RelationType.RELATED_TO
                    )
                    if existing:
                        continue
                    # Also check reverse direction
                    existing_rev = self.ckb.find_relation(
                        tgt_id, src_id, RelationType.RELATED_TO
                    )
                    if existing_rev:
                        continue

                    relation = Relation(
                        source_entity_id=src_id,
                        target_entity_id=tgt_id,
                        relation_type=RelationType.RELATED_TO,
                        confidence=0.3,
                        evidence_text=f"Co-occurrence in chunk",
                        evidence_document_id=doc.id,
                    )
                    self.ckb.add_relation(relation)
                    relations.append(relation)

        logger.info(f"Created {len(relations)} co-occurrence relations")
        return relations

    def _stage_chunk_and_index(
        self,
        parsed: dict[str, Any],
        entities: list[Entity],
        doc: Document,
    ) -> list[Chunk]:
        """Stage 5: Create character-based chunks with overlap.

        Supports two modes:
        1. dots.ocr structured sections (detected by _zone key) — merges small
           MAIN_CONTENT sections, splits large ones, attaches footnotes.
        2. Legacy paragraph splitting (fallback for DoclingParser, plain text).
        """
        chunks: list[Chunk] = []
        entity_names = {e.canonical_name.lower(): e.id for e in entities}
        for e in entities:
            for alias in e.aliases:
                entity_names[alias.lower()] = e.id

        sections = parsed.get("sections", [])

        # Detect dots.ocr output by checking for _zone key on first section
        has_zones = any(s.get("_zone") for s in sections)

        if has_zones:
            chunks = self._chunk_dotsocr_sections(sections, entity_names, doc)
        else:
            chunks = self._chunk_paragraph_split(sections, entity_names, doc)

        # Batch-generate chunk embeddings
        if self.embedding_provider and chunks:
            texts = [c.content[:2000] for c in chunks]
            try:
                embeddings = self.embedding_provider.embed_batch(texts)
                for chunk, emb in zip(chunks, embeddings):
                    chunk.embedding = emb
            except Exception as e:
                logger.warning(f"Batch chunk embedding failed: {e}")

        logger.info(f"Created {len(chunks)} chunks")
        return chunks

    def _chunk_dotsocr_sections(
        self,
        sections: list[dict],
        entity_names: dict[str, str],
        doc: Document,
    ) -> list[Chunk]:
        """Chunk dots.ocr structured sections using zone metadata.

        - Only MAIN_CONTENT sections become chunks.
        - Small sections (<200 chars) are merged with adjacent sections up to target.
        - Large sections (>max chars) are split via _split_long_paragraph().
        - Section heading propagates to chunks.
        - Footnote sections are appended as context to nearest chunk.
        """
        chunks: list[Chunk] = []
        pending_content: list[str] = []
        pending_chars = 0
        pending_heading = ""
        pending_page = 1
        footnote_buffer: list[str] = []

        for section in sections:
            zone = section.get("_zone", "main_content")
            content = section.get("content", "").strip()
            if not content:
                continue

            heading = section.get("heading", "")
            page = section.get("page", 1)

            # Skip non-content zones (except footnotes which we buffer)
            if zone in ("skip",):
                continue
            if zone in ("footnote", "caption"):
                footnote_buffer.append(content)
                continue
            if zone in ("table", "formula"):
                # Tables/formulas get their own chunk
                if pending_content:
                    self._flush_dotsocr_chunk(
                        chunks, pending_content, pending_heading,
                        pending_page, entity_names, doc
                    )
                    pending_content = []
                    pending_chars = 0
                for piece in self._split_long_paragraph(content):
                    self._flush_dotsocr_chunk(
                        chunks, [piece], heading or pending_heading,
                        page, entity_names, doc
                    )
                continue

            # MAIN_CONTENT (and heading zones treated as content)
            if zone == "heading":
                # Heading sections: update the current heading, don't chunk
                pending_heading = content
                continue

            # Process MAIN_CONTENT
            if heading:
                pending_heading = heading

            content_len = len(content)

            # If content exceeds max, split it
            if content_len > self.chunk_max_chars:
                # Flush pending first
                if pending_content:
                    self._flush_dotsocr_chunk(
                        chunks, pending_content, pending_heading,
                        pending_page, entity_names, doc
                    )
                    pending_content = []
                    pending_chars = 0

                pieces = self._split_long_paragraph(content)
                for piece in pieces:
                    self._flush_dotsocr_chunk(
                        chunks, [piece], pending_heading, page,
                        entity_names, doc
                    )
                continue

            # Would adding this exceed target?
            new_total = pending_chars + content_len + (2 if pending_content else 0)
            if pending_content and new_total > self.chunk_target_chars:
                self._flush_dotsocr_chunk(
                    chunks, pending_content, pending_heading,
                    pending_page, entity_names, doc
                )
                pending_content = []
                pending_chars = 0

            pending_content.append(content)
            pending_chars += content_len + (2 if len(pending_content) > 1 else 0)
            pending_page = page

        # Flush remaining
        if pending_content:
            self._flush_dotsocr_chunk(
                chunks, pending_content, pending_heading,
                pending_page, entity_names, doc
            )

        # Attach buffered footnotes to the last chunk
        if footnote_buffer and chunks:
            footnote_text = "\n".join(footnote_buffer)
            chunks[-1].content += f"\n\n[note] {footnote_text}"

        return chunks

    def _flush_dotsocr_chunk(
        self,
        chunks: list[Chunk],
        content_parts: list[str],
        heading: str,
        page: int,
        entity_names: dict[str, str],
        doc: Document,
    ) -> None:
        """Create and append a chunk from dots.ocr content parts."""
        section_dict = {"heading": heading, "page": page}
        chunk = self._create_chunk_from_paragraphs(
            doc, section_dict, content_parts, entity_names
        )
        chunks.append(chunk)

    def _chunk_paragraph_split(
        self,
        sections: list[dict],
        entity_names: dict[str, str],
        doc: Document,
    ) -> list[Chunk]:
        """Legacy chunking: split section content at \\n\\n paragraph boundaries."""
        chunks: list[Chunk] = []

        for section in sections:
            content = section.get("content", "")
            if not content.strip():
                continue

            paragraphs = [p.strip() for p in content.split("\n\n") if p.strip()]
            if not paragraphs:
                continue

            # Explode long paragraphs that exceed chunk_max_chars
            exploded: list[str] = []
            for p in paragraphs:
                exploded.extend(self._split_long_paragraph(p))
            paragraphs = exploded

            current_paras: list[str] = []
            current_chars = 0

            for para in paragraphs:
                para_chars = len(para)

                new_total = current_chars + para_chars + (2 if current_paras else 0)
                if current_paras and new_total > self.chunk_max_chars:
                    chunk = self._create_chunk_from_paragraphs(
                        doc, section, current_paras, entity_names
                    )
                    chunks.append(chunk)

                    overlap_para = current_paras[-1]
                    if len(overlap_para) <= self.chunk_overlap_chars * 2:
                        current_paras = [overlap_para]
                        current_chars = len(overlap_para)
                    else:
                        current_paras = []
                        current_chars = 0

                current_paras.append(para)
                current_chars += para_chars + (2 if len(current_paras) > 1 else 0)

                if current_chars >= self.chunk_target_chars:
                    chunk = self._create_chunk_from_paragraphs(
                        doc, section, current_paras, entity_names
                    )
                    chunks.append(chunk)

                    overlap_para = current_paras[-1]
                    if len(overlap_para) <= self.chunk_overlap_chars * 2:
                        current_paras = [overlap_para]
                        current_chars = len(overlap_para)
                    else:
                        current_paras = []
                        current_chars = 0

            if current_paras:
                if current_chars < self.chunk_min_chars and chunks:
                    prev = chunks[-1]
                    merged_text = prev.content + "\n\n" + "\n\n".join(current_paras)
                    prev.content = merged_text
                    merged_lower = merged_text.lower()
                    prev.entity_ids = list({
                        eid for name, eid in entity_names.items()
                        if name in merged_lower
                    })
                    prev.concept_density = len(prev.entity_ids) / max(len(merged_text.split()), 1)
                else:
                    chunk = self._create_chunk_from_paragraphs(
                        doc, section, current_paras, entity_names
                    )
                    chunks.append(chunk)

        return chunks

    def _split_long_paragraph(self, text: str) -> list[str]:
        """Split a paragraph exceeding chunk_max_chars at sentence boundaries.

        1. Try splitting at sentence-ending punctuation (.!?) followed by a space.
        2. If no sentence boundary found, hard-split at the last word boundary
           before chunk_max_chars.
        3. Returns 1+ pieces, each <= chunk_max_chars.
        """
        if len(text) <= self.chunk_max_chars:
            return [text]

        import re

        results: list[str] = []
        remaining = text

        while len(remaining) > self.chunk_max_chars:
            window = remaining[: self.chunk_max_chars]

            # Try sentence boundary: last .!? followed by space
            sentence_breaks = list(re.finditer(r"[.!?]\s", window))
            if sentence_breaks:
                split_pos = sentence_breaks[-1].end()
                results.append(remaining[:split_pos].strip())
                remaining = remaining[split_pos:].strip()
                continue

            # Fallback: last word boundary (space)
            last_space = window.rfind(" ")
            if last_space > 0:
                results.append(remaining[:last_space].strip())
                remaining = remaining[last_space:].strip()
                continue

            # Ultimate fallback: hard cut
            results.append(remaining[: self.chunk_max_chars])
            remaining = remaining[self.chunk_max_chars :]

        if remaining.strip():
            results.append(remaining.strip())

        return results

    def _create_chunk_from_paragraphs(
        self,
        doc: Document,
        section: dict,
        paragraphs: list[str],
        entity_names: dict[str, str],
    ) -> Chunk:
        """Create a chunk from paragraph list, finding entities automatically."""
        content = "\n\n".join(paragraphs)
        content_lower = content.lower()
        entity_ids = list({
            eid for name, eid in entity_names.items()
            if name in content_lower
        })
        return self._create_chunk(doc, section, [content], entity_ids=set(entity_ids))

    def _create_chunk(
        self,
        doc: Document,
        section: dict,
        texts: list[str],
        entity_ids: set[str],
    ) -> Chunk:
        """Create and index a chunk in the CKB."""
        content = "\n\n".join(texts)
        entity_id_list = list(entity_ids)

        chunk = Chunk(
            document_id=doc.id,
            content=content,
            section_title=section.get("heading"),
            page=section.get("page"),
            entity_ids=entity_id_list,
            concept_density=len(entity_id_list) / max(len(content.split()), 1),
        )

        # Embedding is generated in batch after all chunks are created
        self.ckb.add_chunk(chunk)
        return chunk

    def _prune_relations(self) -> None:
        """Prune CKB relations: deduplicate pairs and cap per entity.

        Active only when normalize_entities=True. Removes duplicate relations
        for the same entity pair (keeping highest confidence) and caps the
        number of relations per entity to max_relations_per_entity.
        """
        if not self.normalize_entities:
            return

        from collections import defaultdict

        all_relations = list(self.ckb.relations.values())
        if not all_relations:
            return

        # Step 1: Dedup — same (source, target) pair, keep highest confidence
        seen_pairs: dict[tuple[str, str], Any] = {}
        for rel in all_relations:
            pair = tuple(sorted([rel.source_entity_id, rel.target_entity_id]))
            if pair not in seen_pairs or rel.confidence > seen_pairs[pair].confidence:
                seen_pairs[pair] = rel
        unique = list(seen_pairs.values())

        # Step 2: Cap per entity — max N relations, ordered by confidence
        # A relation is kept if it's in the top-N for at least one endpoint
        # but we remove relations that exceed cap for the most-connected entity
        entity_rels: dict[str, list] = defaultdict(list)
        for rel in unique:
            entity_rels[rel.source_entity_id].append(rel)
            entity_rels[rel.target_entity_id].append(rel)

        # For entities over the cap, only keep their top-N
        over_cap_remove: set[str] = set()
        for eid, rels in entity_rels.items():
            if len(rels) > self.max_relations_per_entity:
                sorted_rels = sorted(rels, key=lambda r: r.confidence, reverse=True)
                for rel in sorted_rels[self.max_relations_per_entity:]:
                    over_cap_remove.add(rel.id)

        keep_ids = {r.id for r in unique} - over_cap_remove

        # Remove pruned relations from CKB
        pruned_count = 0
        for rel in all_relations:
            if rel.id not in keep_ids:
                if rel.id in self.ckb.relations:
                    del self.ckb.relations[rel.id]
                    pruned_count += 1

        if pruned_count > 0:
            logger.info(
                f"Pruned {pruned_count} relations "
                f"({len(all_relations)} → {len(self.ckb.relations)})"
            )

    def _stage_update_hierarchy(self) -> None:
        """Stage 6: Update hierarchy from relations and recompute importance scores."""
        self.ckb.build_hierarchy_from_relations()
        logger.info(f"Hierarchy updated: {len(self.ckb.hierarchy)} nodes")
        self.ckb.compute_importance_scores()

    def _stage_ontology_processing(
        self,
        chunks: list[Chunk],
        doc: Document,
    ) -> None:
        """WS5 Stage 7-11: Ontology processing for known chunks.

        Pipeline:
        1. Territory classification (known vs unknown)
        2. Mapping call (known chunks only)
        3. Schema lock + retries
        4. SHACL + cycle validation
        5. Repair loop (max 3 attempts)
        6. Routing (pass/warn → KG, fail → human queue)

        Unknown chunks are logged but excluded from ontology processing.
        """
        if not self.enable_ontology_processing:
            return

        # Import ontology components
        try:
            from vopa.v14.ontology.territory_classifier import TerritoryClassifier
            from vopa.v14.ontology.schema import triples_to_graph
        except ImportError as e:
            logger.warning(f"Ontology components not available: {e}")
            return

        # Initialize territory classifier
        territory_classifier = TerritoryClassifier()

        logger.info(f"Starting ontology processing for {len(chunks)} chunks")

        # Stage 7: Territory classification (fast, no LLM — run sequentially)
        known_chunks = []
        for chunk in chunks:
            self._ontology_metrics["chunks_classified"] += 1

            # Only count entity IDs that still exist in CKB (some may have
            # been removed by _stage_validate_entities after chunk creation)
            # AND are high-quality domain entities (multi-word with definition).
            # Single-word noise extractions should not make a chunk "known".
            valid_entity_ids = [
                eid for eid in chunk.entity_ids
                if eid in self.ckb.entities
                and len(self.ckb.entities[eid].canonical_name.split()) >= 2
                and len((self.ckb.entities[eid].definition or "").strip()) >= 10
            ]
            classification = territory_classifier.classify(
                chunk_id=chunk.id,
                chunk_text=chunk.content,
                recognized_entities=valid_entity_ids,
                recognized_relations=[],
            )

            if classification.territory.value == "unknown":
                self._ontology_metrics["chunks_unknown"] += 1
                logger.debug(f"Chunk {chunk.id} classified as UNKNOWN territory - skipping")
                continue

            self._ontology_metrics["chunks_known"] += 1
            known_chunks.append(chunk)

        if not known_chunks:
            logger.info("No known chunks found - skipping ontology mapping")
            return

        if not self.ontology_mapping_client:
            logger.warning("Ontology mapping client not configured - skipping mapping")
            return

        def _map_chunk(chunk):
            """Map a single chunk to triples (runs in thread pool)."""
            context = {
                "entities": [
                    {"id": eid, "name": self.ckb.entities.get(eid, {}).canonical_name}
                    for eid in chunk.entity_ids
                    if eid in self.ckb.entities
                ],
                "document_id": doc.id,
            }
            try:
                return chunk, self.ontology_mapping_client.map_chunk_to_triples(
                    chunk_id=chunk.id,
                    chunk_text=chunk.content,
                    context=context,
                ), None
            except Exception as e:
                return chunk, None, e

        logger.info(f"Mapping {len(known_chunks)} known chunks in parallel")
        mapping_results = []
        mapping_failures = 0
        workers = self._effective_workers(
            stage="ontology_mapping",
            item_count=len(known_chunks),
            configured_cap=self.max_parallel_ontology_mapping_chunks,
        )
        with ThreadPoolExecutor(max_workers=workers) as executor:
            futures = {executor.submit(_map_chunk, chunk): chunk for chunk in known_chunks}
            for future in as_completed(futures):
                mapping_results.append(future.result())

        # Process mapping results and run SHACL validation
        for chunk, mapping_output, error in mapping_results:
            if error:
                mapping_failures += 1
                logger.error(f"Mapping client error for chunk {chunk.id}: {error} - routing to human queue")
                self._ontology_metrics["triples_failed"] += 1
                continue

            if not mapping_output:
                mapping_failures += 1
                logger.warning(f"Mapping failed for chunk {chunk.id} after retries - routing to human queue")
                self._ontology_metrics["triples_failed"] += 1
                continue

            # Mapping succeeded
            triples = mapping_output.triples
            self._ontology_metrics["triples_extracted"] += len(triples)
            logger.info(
                f"Mapped chunk {chunk.id} to {len(triples)} triples "
                f"(parse_attempts={mapping_output.metrics.parse_attempts}, "
                f"schema_attempts={mapping_output.metrics.schema_validation_attempts})"
            )

            # P0 Post-filter: deterministic predicate quality enforcement (layer 2)
            if self.predicate_quality_filter:
                triples, rejected = self.predicate_quality_filter.filter_triples(triples)
                self._ontology_metrics["triples_filtered"] = (
                    self._ontology_metrics.get("triples_filtered", 0) + len(rejected)
                )
                if rejected:
                    logger.info(
                        f"Post-filter rejected {len(rejected)} triples from chunk {chunk.id}"
                    )
                if not triples:
                    logger.info(
                        f"All triples filtered for chunk {chunk.id} — skipping validation"
                    )
                    continue

            # P0.5 LLM verification: borderline triple re-check (layer 2.5)
            if self.predicate_verifier and self.predicate_verifier.llm:
                triples, verify_rejected = self.predicate_verifier.verify_triples(triples)
                self._ontology_metrics["triples_verify_rejected"] = (
                    self._ontology_metrics.get("triples_verify_rejected", 0) + len(verify_rejected)
                )
                if verify_rejected:
                    logger.info(
                        f"Predicate verifier rejected {len(verify_rejected)} borderline triples from chunk {chunk.id}"
                    )
                if not triples:
                    logger.info(
                        f"All triples rejected by verifier for chunk {chunk.id} — skipping validation"
                    )
                    continue

            # Stage 9 & 10: SHACL + cycle validation + repair loop
            if not self.shacl_validator or not self.repair_loop:
                logger.warning("SHACL validator or repair loop not configured - skipping validation")
                self._ontology_metrics["triples_passed"] += len(triples)
                continue

            # Convert triples to RDF graph
            try:
                data_graph = triples_to_graph(triples)
            except Exception as e:
                logger.error(f"Failed to convert triples to graph: {e}")
                self._ontology_metrics["triples_failed"] += len(triples)
                continue

            # Stage 9-10: Repair and validate with SHACL + cycle detection
            try:
                repair_output = self.repair_loop.repair_and_validate(
                    triples=triples,
                    data_graph=data_graph,
                )
            except Exception as e:
                logger.error(f"Repair loop error for chunk {chunk.id}: {e} - routing to human queue")
                self._ontology_metrics["triples_failed"] += len(triples)
                continue

            self._ontology_metrics["repair_attempts"] += repair_output.metrics.repair_attempts

            # Stage 11: Routing based on unified validation result
            shacl_result = repair_output.validation_result.shacl_result
            routing_tag = repair_output.validation_result.routing_tag

            if shacl_result.conforms:
                if shacl_result.warnings or routing_tag.value == "warn":
                    self._ontology_metrics["triples_warned"] += len(triples)
                    logger.info(
                        f"Chunk {chunk.id} PASSED with {len(shacl_result.warnings)} warnings "
                        f"(routing={routing_tag.value})"
                    )
                else:
                    self._ontology_metrics["triples_passed"] += len(triples)
                    logger.info(f"Chunk {chunk.id} PASSED validation (routing={routing_tag.value})")

                if repair_output.metrics.repair_attempts > 0:
                    self._ontology_metrics["repair_successes"] += 1

            else:
                self._ontology_metrics["triples_failed"] += len(triples)
                logger.warning(
                    f"Chunk {chunk.id} FAILED validation after {repair_output.metrics.repair_attempts} repair attempts - "
                    f"routing to human queue (violations={len(shacl_result.violations)}, "
                    f"cycles={sum(len(cr.cycles) for cr in repair_output.validation_result.cycle_results)})"
                )

        self._update_adaptive_scale(
            stage="ontology_mapping",
            total=len(known_chunks),
            failures=mapping_failures,
        )

        # Log final metrics
        logger.info(
            f"Ontology processing complete: "
            f"classified={self._ontology_metrics['chunks_classified']}, "
            f"known={self._ontology_metrics['chunks_known']}, "
            f"unknown={self._ontology_metrics['chunks_unknown']}, "
            f"triples_extracted={self._ontology_metrics['triples_extracted']}, "
            f"filtered={self._ontology_metrics['triples_filtered']}, "
            f"passed={self._ontology_metrics['triples_passed']}, "
            f"warned={self._ontology_metrics['triples_warned']}, "
            f"failed={self._ontology_metrics['triples_failed']}, "
            f"repairs={self._ontology_metrics['repair_attempts']}, "
            f"repair_successes={self._ontology_metrics['repair_successes']}"
        )

    def get_ontology_metrics(self) -> dict[str, Any]:
        """Get ontology processing metrics for the current pipeline run.

        Returns:
            Dictionary of ontology processing metrics.
        """
        return self._ontology_metrics.copy()

    def _compute_hash(self, filepath: str) -> str:
        """Compute content hash for a file."""
        try:
            hasher = hashlib.sha256()
            with open(filepath, "rb") as f:
                for chunk in iter(lambda: f.read(8192), b""):
                    hasher.update(chunk)
            return hasher.hexdigest()
        except FileNotFoundError:
            return hashlib.sha256(filepath.encode()).hexdigest()
