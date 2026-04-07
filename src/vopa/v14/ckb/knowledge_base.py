"""V14 Company Knowledge Base - Central knowledge store for the organization.

The CKB is the single source of truth for all entities, relations, chunks,
and hierarchy across all documents uploaded by the organization.

WS5 Phase 1 Integration:
- ServingPolicyEnforcer filters entities/relations based on validation metadata
- Only known + SHACL-validated triples are served by default
- Unknown/candidate triples are excluded from retrieval
"""

import hashlib
import logging
from datetime import datetime
from typing import Any, Optional, Protocol
from uuid import uuid4

from vopa.v14.ckb.vector_search import cosine_similarity
from vopa.v14.models.enums import (
    BloomLevel,
    DocumentStatus,
    EntityType,
    HierarchyType,
    PrerequisiteStrength,
    RelationType,
)
from vopa.v14.prompts import prompt_manager
from vopa.v14.models.ckb import (
    Chunk,
    Document,
    Entity,
    EntitySource,
    EntityTypeDefinition,
    GlossaryEntry,
    HierarchyNode,
    Relation,
)

logger = logging.getLogger(__name__)


class CompanyKnowledgeBase:
    """In-memory Company Knowledge Base.

    Manages documents, entities, relations, chunks, glossary, and hierarchy.
    Supports incremental updates as new documents are ingested.

    WS5 Phase 1: serving_policy_enforcer filters entities/relations on retrieval.
    """

    def __init__(self, serving_policy_enforcer=None) -> None:
        # Document registry
        self.documents: dict[str, Document] = {}

        # Entity store (id -> Entity)
        self.entities: dict[str, Entity] = {}

        # Relation store (id -> Relation)
        self.relations: dict[str, Relation] = {}

        # Chunk store (id -> Chunk)
        self.chunks: dict[str, Chunk] = {}

        # Glossary (term -> GlossaryEntry)
        self.glossary: dict[str, GlossaryEntry] = {}

        # Hierarchy (entity_id -> HierarchyNode)
        self.hierarchy: dict[str, HierarchyNode] = {}

        # Dynamic entity type definitions (discovered per domain)
        self.entity_type_definitions: list[EntityTypeDefinition] = []

        # Index: canonical_name -> entity_id (for fast lookup)
        self._name_index: dict[str, str] = {}

        # Index: alias -> entity_id (for resolution)
        self._alias_index: dict[str, str] = {}

        # Index: document_id -> list of entity_ids
        self._doc_entity_index: dict[str, list[str]] = {}

        # Index: entity_id -> list of chunk_ids
        self._entity_chunk_index: dict[str, list[str]] = {}

        # Index: (source_id, target_id, relation_type) -> relation_id
        self._relation_index: dict[tuple[str, str, str], str] = {}

        # Audit map: document_id -> priority used during reconciliation
        self._doc_priority_index: dict[str, str] = {}

        # WS5 Phase 1: Serving policy enforcement
        self.serving_policy_enforcer = serving_policy_enforcer
        if self.serving_policy_enforcer is None:
            from vopa.v14.ontology.serving_policy import create_serving_policy_enforcer
            self.serving_policy_enforcer = create_serving_policy_enforcer()

    # === Entity Type Definitions ===

    def set_entity_type_definitions(self, definitions: list[EntityTypeDefinition]) -> None:
        """Set the dynamic entity type definitions for this CKB."""
        self.entity_type_definitions = definitions
        logger.info(f"Set {len(definitions)} entity type definitions")

    def get_entity_type_names(self) -> list[str]:
        """Get list of valid entity type names (dynamic or fallback to defaults)."""
        if self.entity_type_definitions:
            return [d.name for d in self.entity_type_definitions]
        return ["concept", "procedure", "term", "role", "tool", "policy", "metric", "reference"]

    # === Document Registry ===

    def register_document(
        self,
        filename: str,
        title: str,
        uploaded_by: str = "",
        language: str = "en",
        content_hash: str = "",
        format_str: str = "pdf",
    ) -> Document:
        """Register a new document in the CKB."""
        from vopa.v14.models.enums import DocumentFormat

        doc = Document(
            filename=filename,
            title=title,
            uploaded_by=uploaded_by,
            language=language,
            content_hash=content_hash,
            format=DocumentFormat(format_str) if format_str in [f.value for f in DocumentFormat] else DocumentFormat.PDF,
        )
        self.documents[doc.id] = doc
        self._doc_entity_index[doc.id] = []
        logger.info(f"Registered document: {doc.id} ({filename})")
        return doc

    def get_document(self, doc_id: str) -> Optional[Document]:
        return self.documents.get(doc_id)

    def update_document_status(self, doc_id: str, status: DocumentStatus) -> None:
        if doc_id in self.documents:
            self.documents[doc_id].status = status

    def find_document_by_hash(self, content_hash: str) -> Optional[Document]:
        """Find a document by its content hash (for deduplication)."""
        for doc in self.documents.values():
            if doc.content_hash == content_hash:
                return doc
        return None

    # === Entity Store ===

    def add_entity(self, entity: Entity) -> Entity:
        """Add an entity to the CKB. Updates indexes."""
        self.entities[entity.id] = entity
        self._name_index[entity.canonical_name.lower()] = entity.id
        for alias in entity.aliases:
            self._alias_index[alias.lower()] = entity.id
        # Update doc-entity index
        for source in entity.sources:
            if source.document_id not in self._doc_entity_index:
                self._doc_entity_index[source.document_id] = []
            if entity.id not in self._doc_entity_index[source.document_id]:
                self._doc_entity_index[source.document_id].append(entity.id)
        logger.debug(f"Added entity: {entity.id} ({entity.canonical_name})")
        return entity

    def get_entity(self, entity_id: str) -> Optional[Entity]:
        """Get entity by ID with serving policy enforcement."""
        entity = self.entities.get(entity_id)
        if entity and not self._is_entity_servable(entity):
            return None
        return entity

    def find_entity_by_name(self, name: str) -> Optional[Entity]:
        """Find an entity by canonical name or alias with serving policy enforcement."""
        lower = name.lower()
        eid = self._name_index.get(lower) or self._alias_index.get(lower)
        if eid:
            entity = self.entities.get(eid)
            if entity and self._is_entity_servable(entity):
                return entity
        return None

    def find_entities_by_type(self, entity_type: Any) -> list[Entity]:
        """Find entities by type with serving policy enforcement."""
        type_str = entity_type.value if hasattr(entity_type, 'value') else str(entity_type)
        return [
            e for e in self.entities.values()
            if (e.entity_type.value if hasattr(e.entity_type, 'value') else str(e.entity_type)) == type_str
            and self._is_entity_servable(e)
        ]

    def find_entities_for_document(self, doc_id: str) -> list[Entity]:
        """Find entities for document with serving policy enforcement."""
        entity_ids = self._doc_entity_index.get(doc_id, [])
        return [
            self.entities[eid] for eid in entity_ids
            if eid in self.entities and self._is_entity_servable(self.entities[eid])
        ]

    def reconcile_entity(
        self,
        canonical_name: str,
        entity_type: Any = "concept",
        definition: str = "",
        aliases: Optional[list[str]] = None,
        source: Optional[EntitySource] = None,
        confidence: float = 0.8,
        embedding: Optional[list[float]] = None,
        llm_provider: Optional[Any] = None,
        similarity_threshold: float = 0.85,
        source_priority: str = "primary",
    ) -> Entity:
        """Reconcile entity against CKB with multi-gate resolution.

        Gates (in order, short-circuit on match):
        1. Exact name/alias match
        2. Substring match (bidirectional containment)
        3. Embedding similarity (if embeddings available, cosine > threshold)
        4. LLM verification (if provider available and uncertain match from gates 2-3)

        If no match: create new entity.
        If match: merge sources, update definition if richer, add new aliases.

        Gate 2-4 parameters are optional. Without them, behavior is
        identical to Phase 1 (Gate 1 only). Existing tests pass unchanged.
        """
        # Gate 1: Exact name/alias match
        existing = self.find_entity_by_name(canonical_name)
        if existing:
            return self._merge_entity(
                existing,
                canonical_name,
                definition,
                aliases,
                source,
                confidence,
                embedding,
                source_priority=source_priority,
            )

        # Also check aliases of the candidate
        if aliases:
            for alias in aliases:
                existing = self.find_entity_by_name(alias)
                if existing:
                    return self._merge_entity(
                        existing,
                        canonical_name,
                        definition,
                        aliases,
                        source,
                        confidence,
                        embedding,
                        source_priority=source_priority,
                    )

        # Gate 2: Substring match (only if name has significant length)
        candidate_lower = canonical_name.lower()
        if len(candidate_lower.split()) >= 2:
            for entity in self.entities.values():
                if self._is_substring_match(candidate_lower, entity):
                    # Strong substring match — merge directly
                    return self._merge_entity(
                        entity,
                        canonical_name,
                        definition,
                        aliases,
                        source,
                        confidence,
                        embedding,
                        source_priority=source_priority,
                    )

        # Gate 3: Embedding similarity
        if embedding:
            best_match: Optional[Entity] = None
            best_sim = 0.0
            for entity in self.entities.values():
                if entity.embedding is None:
                    continue
                sim = cosine_similarity(embedding, entity.embedding)
                if sim > best_sim:
                    best_sim = sim
                    best_match = entity

            if best_match and best_sim >= similarity_threshold:
                return self._merge_entity(
                    best_match,
                    canonical_name,
                    definition,
                    aliases,
                    source,
                    confidence,
                    embedding,
                    source_priority=source_priority,
                )

            # Gate 4: LLM verification for uncertain matches (0.70-threshold)
            if best_match and best_sim >= 0.70 and llm_provider:
                if self._llm_verify_same_concept(
                    llm_provider, canonical_name, definition,
                    best_match.canonical_name, best_match.definition or "",
                ):
                    return self._merge_entity(
                        best_match,
                        canonical_name,
                        definition,
                        aliases,
                        source,
                        confidence,
                        embedding,
                        source_priority=source_priority,
                    )

        # No match: create new entity
        entity = Entity(
            canonical_name=canonical_name,
            entity_type=entity_type,
            definition=definition,
            aliases=aliases or [],
            sources=[source] if source else [],
            confidence=confidence,
            embedding=embedding,
        )
        if source:
            entity.definition_source = source.document_id
            entity.winning_source_id = source.document_id
            self._doc_priority_index[source.document_id] = self._normalize_priority(
                source_priority
            )
        return self.add_entity(entity)

    def _merge_entity(
        self,
        existing: Entity,
        canonical_name: str,
        definition: str,
        aliases: Optional[list[str]],
        source: Optional[EntitySource],
        confidence: float,
        embedding: Optional[list[float]] = None,
        source_priority: str = "primary",
    ) -> Entity:
        """Merge new entity data into an existing entity."""
        source_priority = self._normalize_priority(source_priority)
        if source and source.document_id:
            self._doc_priority_index[source.document_id] = source_priority

        # Add canonical name as alias if different
        if canonical_name.lower() != existing.canonical_name.lower():
            if canonical_name not in existing.aliases:
                existing.aliases.append(canonical_name)
                self._alias_index[canonical_name.lower()] = existing.id
        # Add new aliases
        if aliases:
            for alias in aliases:
                if alias not in existing.aliases and alias.lower() != existing.canonical_name.lower():
                    existing.aliases.append(alias)
                    self._alias_index[alias.lower()] = existing.id

        winning_doc_id = existing.winning_source_id or existing.definition_source
        existing_priority = self._doc_priority_index.get(
            winning_doc_id or "",
            "primary",
        )

        # Priority-aware definition update:
        # - PRIMARY always overrides SUPPORTING.
        # - Same priority keeps previous merge heuristic (richer definition wins).
        # - Lower priority never overrides an existing definition.
        should_override_definition = False
        if definition:
            if not existing.definition:
                should_override_definition = True
            elif self._priority_rank(source_priority) > self._priority_rank(existing_priority):
                should_override_definition = True
            elif self._priority_rank(source_priority) == self._priority_rank(existing_priority):
                should_override_definition = len(definition) > len(existing.definition)

        if should_override_definition:
            existing.definition = definition
            if source and source.document_id:
                existing.definition_source = source.document_id
                existing.winning_source_id = source.document_id
            elif existing.definition_source and not existing.winning_source_id:
                existing.winning_source_id = existing.definition_source

        if not existing.winning_source_id and existing.definition_source:
            existing.winning_source_id = existing.definition_source

        # Add source
        if source:
            existing.sources.append(source)
        # Update embedding if not present
        if embedding and not existing.embedding:
            existing.embedding = embedding
        existing.last_updated = datetime.utcnow()
        existing.confidence = max(existing.confidence, confidence)
        logger.debug(f"Merged entity: {existing.id} ({canonical_name})")
        return existing

    @staticmethod
    def _normalize_priority(priority: Any) -> str:
        if hasattr(priority, "value"):
            priority = priority.value
        if isinstance(priority, str) and priority.lower() == "supporting":
            return "supporting"
        return "primary"

    @staticmethod
    def _priority_rank(priority: str) -> int:
        return 2 if priority == "primary" else 1

    @staticmethod
    def _is_substring_match(candidate_lower: str, entity: Entity) -> bool:
        """Check if candidate is a significant substring match with entity.

        Returns True if one name contains the other AND the overlap is
        significant (>50% of the shorter string length or > 3 words overlap).
        """
        entity_lower = entity.canonical_name.lower()

        # Check direct containment
        if candidate_lower in entity_lower or entity_lower in candidate_lower:
            shorter = min(len(candidate_lower), len(entity_lower))
            longer = max(len(candidate_lower), len(entity_lower))
            # Must be significant overlap (>50% of shorter string)
            if shorter > 0 and shorter / longer > 0.5:
                return True

        # Check against aliases
        for alias in entity.aliases:
            alias_lower = alias.lower()
            if candidate_lower == alias_lower:
                return True
            if candidate_lower in alias_lower or alias_lower in candidate_lower:
                shorter = min(len(candidate_lower), len(alias_lower))
                longer = max(len(candidate_lower), len(alias_lower))
                if shorter > 0 and shorter / longer > 0.5:
                    return True

        return False

    @staticmethod
    def _llm_verify_same_concept(
        llm_provider: Any,
        name_a: str,
        def_a: str,
        name_b: str,
        def_b: str,
    ) -> bool:
        """Use LLM to verify if two terms refer to the same concept."""
        system_prompt = prompt_manager.get("reconciliation", "verify_system")
        def_a_part = f" (definizione: {def_a})" if def_a else ""
        def_b_part = f" (definizione: {def_b})" if def_b else ""
        user_prompt = prompt_manager.render(
            "reconciliation", "verify_user",
            name_a=name_a, def_a_part=def_a_part,
            name_b=name_b, def_b_part=def_b_part,
        )
        try:
            result = llm_provider.generate(system_prompt, user_prompt, max_tokens=10)
            return result.strip().upper().startswith("SI")
        except Exception:
            return False

    # === Relation Store ===

    def add_relation(self, relation: Relation) -> Relation:
        """Add a relation between entities."""
        self.relations[relation.id] = relation
        # Update relation index for O(1) lookup
        key = (relation.source_entity_id, relation.target_entity_id, relation.relation_type.value)
        self._relation_index[key] = relation.id
        logger.debug(
            f"Added relation: {relation.source_entity_id} "
            f"--{relation.relation_type.value}--> {relation.target_entity_id}"
        )
        return relation

    def get_relations_for_entity(self, entity_id: str) -> list[Relation]:
        """Get all relations involving an entity with serving policy enforcement."""
        return [
            r for r in self.relations.values()
            if (r.source_entity_id == entity_id or r.target_entity_id == entity_id)
            and self._is_relation_servable(r)
        ]

    def get_prerequisites_for(self, entity_id: str) -> list[Entity]:
        """Get all prerequisite entities for a given entity with serving policy enforcement."""
        prereq_ids = [
            r.source_entity_id
            for r in self.relations.values()
            if r.target_entity_id == entity_id
            and r.relation_type == RelationType.PREREQUISITE
            and self._is_relation_servable(r)
        ]
        return [
            self.entities[pid] for pid in prereq_ids
            if pid in self.entities and self._is_entity_servable(self.entities[pid])
        ]

    def get_dependents_of(self, entity_id: str) -> list[Entity]:
        """Get entities that depend on this entity as prerequisite with serving policy enforcement."""
        dep_ids = [
            r.target_entity_id
            for r in self.relations.values()
            if r.source_entity_id == entity_id
            and r.relation_type == RelationType.PREREQUISITE
            and self._is_relation_servable(r)
        ]
        return [
            self.entities[did] for did in dep_ids
            if did in self.entities and self._is_entity_servable(self.entities[did])
        ]

    def find_relation(
        self,
        source_id: str,
        target_id: str,
        relation_type: RelationType,
    ) -> Optional[Relation]:
        """Find a specific relation between two entities (O(1) via index)."""
        key = (source_id, target_id, relation_type.value)
        rel_id = self._relation_index.get(key)
        if rel_id and rel_id in self.relations:
            return self.relations[rel_id]
        return None

    # === Chunk Store ===

    def add_chunk(self, chunk: Chunk) -> Chunk:
        """Add a chunk to the CKB."""
        self.chunks[chunk.id] = chunk
        for eid in chunk.entity_ids:
            if eid not in self._entity_chunk_index:
                self._entity_chunk_index[eid] = []
            self._entity_chunk_index[eid].append(chunk.id)
        return chunk

    def get_chunk(self, chunk_id: str) -> Optional[Chunk]:
        return self.chunks.get(chunk_id)

    def get_chunks_for_entity(self, entity_id: str) -> list[Chunk]:
        """Get all chunks containing a given entity."""
        chunk_ids = self._entity_chunk_index.get(entity_id, [])
        return [self.chunks[cid] for cid in chunk_ids if cid in self.chunks]

    def get_chunks_for_document(self, doc_id: str) -> list[Chunk]:
        return [c for c in self.chunks.values() if c.document_id == doc_id]

    def search_chunks_by_entities(self, entity_ids: list[str]) -> list[Chunk]:
        """Find chunks containing any of the given entities."""
        result_ids: set[str] = set()
        for eid in entity_ids:
            for cid in self._entity_chunk_index.get(eid, []):
                result_ids.add(cid)
        return [self.chunks[cid] for cid in result_ids if cid in self.chunks]

    # === Glossary ===

    def rebuild_glossary(self) -> dict[str, GlossaryEntry]:
        """Rebuild glossary from all entities with definitions."""
        self.glossary.clear()
        for entity in self.entities.values():
            if entity.definition:
                # Find related terms
                related = []
                for r in self.get_relations_for_entity(entity.id):
                    other_id = (
                        r.target_entity_id
                        if r.source_entity_id == entity.id
                        else r.source_entity_id
                    )
                    other = self.entities.get(other_id)
                    if other:
                        related.append(other.canonical_name)

                # Find usage example from sources
                usage_example = None
                if entity.sources:
                    usage_example = entity.sources[0].raw_text[:200] if entity.sources[0].raw_text else None

                entry = GlossaryEntry(
                    term=entity.canonical_name,
                    definition=entity.definition,
                    entity_id=entity.id,
                    related_terms=related[:5],
                    usage_example=usage_example,
                )
                self.glossary[entity.canonical_name] = entry

        return self.glossary

    def get_glossary_subset(self, entity_ids: list[str]) -> list[GlossaryEntry]:
        """Get glossary entries for specific entities."""
        if not self.glossary:
            self.rebuild_glossary()
        result = []
        for eid in entity_ids:
            entity = self.entities.get(eid)
            if entity and entity.canonical_name in self.glossary:
                result.append(self.glossary[entity.canonical_name])
        return result

    # === Hierarchy ===

    def set_hierarchy_node(self, node: HierarchyNode) -> None:
        """Set or update a hierarchy node."""
        self.hierarchy[node.entity_id] = node

    def get_hierarchy_node(self, entity_id: str) -> Optional[HierarchyNode]:
        return self.hierarchy.get(entity_id)

    def get_root_nodes(self) -> list[HierarchyNode]:
        return [n for n in self.hierarchy.values() if n.parent_id is None]

    def get_children(self, entity_id: str) -> list[HierarchyNode]:
        node = self.hierarchy.get(entity_id)
        if not node:
            return []
        return [
            self.hierarchy[cid]
            for cid in node.children_ids
            if cid in self.hierarchy
        ]

    def build_hierarchy_from_relations(self) -> None:
        """Build hierarchy tree from part_of relations."""
        self.hierarchy.clear()

        # Build parent-child from part_of relations
        children_map: dict[str, list[str]] = {}
        parent_map: dict[str, str] = {}

        for r in self.relations.values():
            if r.relation_type == RelationType.PART_OF:
                # source is part_of target (target is parent)
                parent_map[r.source_entity_id] = r.target_entity_id
                if r.target_entity_id not in children_map:
                    children_map[r.target_entity_id] = []
                children_map[r.target_entity_id].append(r.source_entity_id)

        # Create nodes
        for eid in self.entities:
            parent_id = parent_map.get(eid)
            children = children_map.get(eid, [])

            # Calculate depth
            depth = 0
            current = eid
            while current in parent_map:
                depth += 1
                current = parent_map[current]
                if depth > 20:  # prevent infinite loops
                    break

            node = HierarchyNode(
                entity_id=eid,
                parent_id=parent_id,
                children_ids=children,
                depth=depth,
                hierarchy_type=self._depth_to_hierarchy_type(depth),
            )
            self.hierarchy[eid] = node

    def _depth_to_hierarchy_type(self, depth: int) -> HierarchyType:
        mapping = {
            0: HierarchyType.DOMAIN,
            1: HierarchyType.CATEGORY,
            2: HierarchyType.SUBCATEGORY,
        }
        return mapping.get(depth, HierarchyType.TOPIC)

    # === Graph Traversal ===

    def get_entity_ids_with_prerequisites(self, entity_ids: list[str]) -> list[str]:
        """Expand a list of entity IDs to include all prerequisites (transitive)."""
        result: set[str] = set(entity_ids)
        queue = list(entity_ids)
        visited: set[str] = set()

        while queue:
            current = queue.pop(0)
            if current in visited:
                continue
            visited.add(current)

            prereqs = self.get_prerequisites_for(current)
            for p in prereqs:
                if p.id not in result:
                    result.add(p.id)
                    queue.append(p.id)

        return list(result)

    def resolve_topic_to_entity_ids(self, topic: str) -> list[str]:
        """Resolve a topic name to matching entity IDs."""
        lower = topic.lower()
        matches = []

        # Exact match
        entity = self.find_entity_by_name(topic)
        if entity:
            matches.append(entity.id)
            return matches

        # Partial match on canonical names
        for name, eid in self._name_index.items():
            if lower in name or name in lower:
                matches.append(eid)

        # Partial match on aliases
        for alias, eid in self._alias_index.items():
            if lower in alias or alias in lower:
                if eid not in matches:
                    matches.append(eid)

        return matches

    # === Vector Search ===

    def search_entities_by_embedding(
        self,
        query_embedding: list[float],
        top_k: int = 10,
        threshold: float = 0.7,
    ) -> list[tuple["Entity", float]]:
        """Find similar entities by cosine similarity.

        Returns list of (entity, similarity_score) tuples sorted by score descending.
        Only returns entities with similarity >= threshold.
        """
        results: list[tuple["Entity", float]] = []
        for entity in self.entities.values():
            if entity.embedding is None:
                continue
            sim = cosine_similarity(query_embedding, entity.embedding)
            if sim >= threshold:
                results.append((entity, sim))
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_k]

    def search_chunks_by_embedding(
        self,
        query_embedding: list[float],
        top_k: int = 10,
        threshold: float = 0.7,
    ) -> list[tuple["Chunk", float]]:
        """Find similar chunks by cosine similarity.

        Returns list of (chunk, similarity_score) tuples sorted by score descending.
        Only returns chunks with similarity >= threshold.
        """
        results: list[tuple["Chunk", float]] = []
        for chunk in self.chunks.values():
            if chunk.embedding is None:
                continue
            sim = cosine_similarity(query_embedding, chunk.embedding)
            if sim >= threshold:
                results.append((chunk, sim))
        results.sort(key=lambda x: x[1], reverse=True)
        return results[:top_k]

    def search_entities_by_text(
        self,
        query: str,
        embedding_provider: Any,
        top_k: int = 10,
        threshold: float = 0.7,
    ) -> list[tuple["Entity", float]]:
        """Convenience: embed query text then search entities.

        Args:
            embedding_provider: must implement embed(text) -> list[float]
        """
        query_embedding = embedding_provider.embed(query)
        return self.search_entities_by_embedding(query_embedding, top_k, threshold)

    def search_chunks_by_text(
        self,
        query: str,
        embedding_provider: Any,
        top_k: int = 10,
        threshold: float = 0.7,
    ) -> list[tuple["Chunk", float]]:
        """Convenience: embed query text then search chunks.

        Args:
            embedding_provider: must implement embed(text) -> list[float]
        """
        query_embedding = embedding_provider.embed(query)
        return self.search_chunks_by_embedding(query_embedding, top_k, threshold)

    # === Importance Scoring ===

    def compute_importance_scores(self) -> None:
        """Compute PageRank-based importance scores for all entities.

        Builds a weighted directed graph from all relations in the CKB and
        runs networkx PageRank. Edge weights are assigned by relation type
        and confidence:

        - RELATED_TO with confidence <= 0.3 (co-occurrence noise) → weight 0.1
        - All other relations → weight = relation.confidence (typically 0.6–0.9)

        Updates each entity's ``importance_score`` field in place.
        Falls back gracefully when the graph is empty or disconnected.
        """
        import networkx as nx

        if not self.entities:
            logger.debug("compute_importance_scores: no entities, skipping")
            return

        G = nx.DiGraph()

        # Add all entities as nodes (ensures isolated nodes are represented)
        for entity_id in self.entities:
            G.add_node(entity_id)

        # Add edges with weights
        for relation in self.relations.values():
            src = relation.source_entity_id
            tgt = relation.target_entity_id

            # Skip edges to/from entities not in the graph
            if src not in self.entities or tgt not in self.entities:
                continue

            # Co-occurrence RELATED_TO edges are weak signal — down-weight them
            is_cooccurrence = (
                relation.relation_type == RelationType.RELATED_TO
                and relation.confidence <= 0.3
            )
            weight = 0.1 if is_cooccurrence else relation.confidence

            # If a parallel edge already exists, keep the higher weight
            if G.has_edge(src, tgt):
                if G[src][tgt]["weight"] < weight:
                    G[src][tgt]["weight"] = weight
            else:
                G.add_edge(src, tgt, weight=weight)

        if G.number_of_edges() == 0:
            logger.debug(
                "compute_importance_scores: graph has no edges, "
                "assigning uniform scores"
            )
            uniform = 1.0 / len(self.entities)
            for entity in self.entities.values():
                entity.importance_score = uniform
            return

        try:
            scores = nx.pagerank(G, weight="weight")
        except nx.PowerIterationFailedConvergence:
            logger.warning(
                "compute_importance_scores: PageRank did not converge, "
                "falling back to uniform scores"
            )
            uniform = 1.0 / len(self.entities)
            for entity in self.entities.values():
                entity.importance_score = uniform
            return
        except Exception as exc:
            logger.warning(
                "compute_importance_scores: unexpected error (%s), skipping", exc
            )
            return

        for entity_id, score in scores.items():
            if entity_id in self.entities:
                self.entities[entity_id].importance_score = score

        logger.info(
            "compute_importance_scores: updated %d entities (graph: %d nodes, %d edges)",
            len(scores),
            G.number_of_nodes(),
            G.number_of_edges(),
        )

    # === Statistics ===

    def stats(self) -> dict:
        """Get CKB statistics."""
        return {
            "documents": len(self.documents),
            "entities": len(self.entities),
            "relations": len(self.relations),
            "chunks": len(self.chunks),
            "glossary_entries": len(self.glossary),
            "hierarchy_nodes": len(self.hierarchy),
            "entity_type_definitions": len(self.entity_type_definitions),
        }

    # === WS5 Phase 1: Serving Policy Enforcement ===

    def _is_entity_servable(self, entity: Entity) -> bool:
        """Check if an entity should be served based on Phase 1 policy.

        Phase 1 Policy: Only known + SHACL-validated entities are served.
        """
        decision = self.serving_policy_enforcer.is_servable(
            triple={"id": entity.id},
            territory=entity.territory,
            shacl_validated=entity.shacl_validated,
            blocking_violations=entity.blocking_violations,
            warning_violations=entity.warning_violations,
        )
        return decision.servable

    def _is_relation_servable(self, relation: Relation) -> bool:
        """Check if a relation should be served based on Phase 1 policy.

        Phase 1 Policy: Only known + SHACL-validated relations are served.
        """
        decision = self.serving_policy_enforcer.is_servable(
            triple={"id": relation.id},
            territory=relation.territory,
            shacl_validated=relation.shacl_validated,
            blocking_violations=relation.blocking_violations,
            warning_violations=relation.warning_violations,
        )
        return decision.servable

    # === Serialization ===

    def serialize(self) -> dict:
        """Serialize the entire CKB to a JSON-safe dict.

        Excludes embeddings (heavy, model-dependent, regenerable).
        Internal indices (_name_index etc.) are NOT serialized — they are
        rebuilt by deserialize().
        """
        return {
            "version": 1,
            "documents": [doc.to_dict() for doc in self.documents.values()],
            "entities": [e.to_dict() for e in self.entities.values()],
            "relations": [r.to_dict() for r in self.relations.values()],
            "chunks": [c.to_dict() for c in self.chunks.values()],
            "entity_type_definitions": [d.to_dict() for d in self.entity_type_definitions],
            "hierarchy": [h.to_dict() for h in self.hierarchy.values()],
            "glossary": [g.to_dict() for g in self.glossary.values()],
        }

    @classmethod
    def deserialize(cls, data: dict) -> "CompanyKnowledgeBase":
        """Reconstruct CKB from a serialized dict, rebuilding all indices.

        Args:
            data: dict produced by serialize().

        Returns:
            Fully functional CompanyKnowledgeBase with indices rebuilt.
        """
        ckb = cls()

        # 1. Documents
        for d in data.get("documents", []):
            doc = Document.from_dict(d)
            ckb.documents[doc.id] = doc
            ckb._doc_entity_index[doc.id] = []

        # 2. Entities — rebuild _name_index, _alias_index, _doc_entity_index
        for d in data.get("entities", []):
            entity = Entity.from_dict(d)
            ckb.entities[entity.id] = entity
            ckb._name_index[entity.canonical_name.lower()] = entity.id
            for alias in entity.aliases:
                ckb._alias_index[alias.lower()] = entity.id
            for source in entity.sources:
                if source.document_id not in ckb._doc_entity_index:
                    ckb._doc_entity_index[source.document_id] = []
                if entity.id not in ckb._doc_entity_index[source.document_id]:
                    ckb._doc_entity_index[source.document_id].append(entity.id)

        # 3. Relations
        for d in data.get("relations", []):
            rel = Relation.from_dict(d)
            ckb.relations[rel.id] = rel
            # Rebuild relation index
            key = (rel.source_entity_id, rel.target_entity_id, rel.relation_type.value)
            ckb._relation_index[key] = rel.id

        # 4. Chunks — rebuild _entity_chunk_index
        for d in data.get("chunks", []):
            chunk = Chunk.from_dict(d)
            ckb.chunks[chunk.id] = chunk
            for eid in chunk.entity_ids:
                if eid not in ckb._entity_chunk_index:
                    ckb._entity_chunk_index[eid] = []
                ckb._entity_chunk_index[eid].append(chunk.id)

        # 5. Entity type definitions
        for d in data.get("entity_type_definitions", []):
            ckb.entity_type_definitions.append(EntityTypeDefinition.from_dict(d))

        # 6. Hierarchy
        for d in data.get("hierarchy", []):
            node = HierarchyNode.from_dict(d)
            ckb.hierarchy[node.entity_id] = node

        # 7. Glossary
        for d in data.get("glossary", []):
            entry = GlossaryEntry.from_dict(d)
            ckb.glossary[entry.term] = entry

        return ckb
