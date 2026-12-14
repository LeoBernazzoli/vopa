"""Structure Builder — deterministic module skeleton from KG + config.

Zero LLM calls. Pure algorithm based on pedagogical rules:
- Cognitive Load Theory (max 7 entities, max 3 new per module)
- Bloom's taxonomy progression (remember → understand → apply → analyze)
- Topological ordering via prerequisite relations
- Gagné's 9 Events template per module
- Spacing/review entities (at least 1 from previous module)

Input:  material config JSON + KG data from FalkorDB
Output: proposed_structure JSONB (list of ModuleSpec dicts)
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import defaultdict
from dataclasses import asdict, dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models.material import Material
from backend.models.project import ProjectDocument

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pedagogical constants (from config/generation/pedagogical_rules.yaml)
# ---------------------------------------------------------------------------

MAX_ENTITIES_PER_MODULE = 7
MAX_NEW_CONCEPTS_PER_MODULE = 3
MIN_REVIEW_CONCEPTS = 1

MODULE_TARGET_MINUTES = 8
MODULE_MAX_MINUTES = 15
MODULE_MIN_MINUTES = 3

# Bloom level ordering (lower index = simpler)
BLOOM_ORDER = ["remember", "understand", "apply", "analyze", "evaluate", "create"]

# Entity type → default Bloom level mapping
ENTITY_TYPE_TO_BLOOM: dict[str, str] = {
    "definition": "remember",
    "concept": "understand",
    "process": "apply",
    "analysis": "analyze",
    "evaluation": "evaluate",
    "creation": "create",
}

# Gagné's 9 Events template sections
GAGNE_SECTIONS = [
    "gain_attention",
    "state_objectives",
    "recall_prior",
    "present_content",
    "provide_guidance",
    "elicit_performance",
    "provide_feedback",
    "assess_performance",
    "enhance_transfer",
]


# ---------------------------------------------------------------------------
# Data structures
# ---------------------------------------------------------------------------


@dataclass
class EntityNode:
    name: str
    entity_type: str
    definition: str = ""
    chunk_ids: list[str] = field(default_factory=list)
    bloom_level: str = "understand"
    # Graph topology
    prerequisites: list[str] = field(default_factory=list)  # entity names this depends on
    part_of: list[str] = field(default_factory=list)  # parent groupings
    is_a: list[str] = field(default_factory=list)  # type hierarchy
    relation_count: int = 0


@dataclass
class ModuleSpec:
    """Output structure for a single module."""

    order_index: int
    title: str
    entities: list[str]  # entity names assigned to this module
    new_entities: list[str]  # entities first introduced here
    review_entities: list[str]  # entities reviewed from earlier modules
    bloom_target: str  # dominant Bloom level
    estimated_duration_min: int
    gagne_sections: list[str]
    transition_hints: list[str]
    focus_entity_ids: list[str] = field(default_factory=list)  # chunk_ids for content gen
    learning_objectives: list[str] = field(default_factory=list)  # from chapter config

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------
# KG data loading
# ---------------------------------------------------------------------------


async def _load_kg_data(
    document_ids: list[uuid.UUID],
) -> tuple[list[EntityNode], list[dict]]:
    """Load entities and relations from FalkorDB for all project documents."""
    from backend.services.falkordb import get_entities, get_relations

    graph_names = [f"kg_{doc_id}" for doc_id in document_ids]

    # FalkorDB client is synchronous — run in thread pool
    entities_raw = await asyncio.to_thread(get_entities, graph_names)
    relations_raw = await asyncio.to_thread(get_relations, graph_names)

    # Build entity nodes
    entities_by_name: dict[str, EntityNode] = {}
    for e in entities_raw:
        name = e["name"]
        if name not in entities_by_name:
            bloom = ENTITY_TYPE_TO_BLOOM.get(e.get("type", ""), "understand")
            entities_by_name[name] = EntityNode(
                name=name,
                entity_type=e.get("type", "concept"),
                definition=e.get("definition", ""),
                chunk_ids=e.get("chunk_ids", []),
                bloom_level=bloom,
            )

    # Build topology from relations
    for rel in relations_raw:
        source = rel["source"]
        target = rel["target"]
        rel_type = rel.get("type", "")

        if source in entities_by_name:
            entities_by_name[source].relation_count += 1
        if target in entities_by_name:
            entities_by_name[target].relation_count += 1

        if rel_type == "prerequisite" and target in entities_by_name:
            entities_by_name[target].prerequisites.append(source)
        elif rel_type == "part_of" and source in entities_by_name:
            entities_by_name[source].part_of.append(target)
        elif rel_type == "is_a" and source in entities_by_name:
            entities_by_name[source].is_a.append(target)

    entities = list(entities_by_name.values())
    return entities, relations_raw


# ---------------------------------------------------------------------------
# Topological sort with prerequisite respect
# ---------------------------------------------------------------------------


def _topological_sort(entities: list[EntityNode]) -> list[EntityNode]:
    """Sort entities respecting prerequisite relations.

    Falls back to Bloom level + relation count ordering for non-prerequisite ties.
    Simple-to-complex: entities with fewer relations come first.
    """
    name_to_entity = {e.name: e for e in entities}
    in_degree: dict[str, int] = {e.name: 0 for e in entities}
    adjacency: dict[str, list[str]] = {e.name: [] for e in entities}

    for e in entities:
        for prereq in e.prerequisites:
            if prereq in name_to_entity:
                in_degree[e.name] += 1
                adjacency[prereq].append(e.name)

    # Kahn's algorithm with bloom-level tie-breaking
    def _sort_key(name: str) -> tuple:
        ent = name_to_entity[name]
        bloom_idx = BLOOM_ORDER.index(ent.bloom_level) if ent.bloom_level in BLOOM_ORDER else 1
        return (bloom_idx, ent.relation_count, name)

    queue = sorted(
        [name for name, deg in in_degree.items() if deg == 0],
        key=_sort_key,
    )
    result: list[EntityNode] = []

    while queue:
        current = queue.pop(0)
        result.append(name_to_entity[current])
        for neighbor in adjacency[current]:
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)
        queue.sort(key=_sort_key)

    # Handle cycles: add remaining entities
    remaining = {e.name for e in entities} - {e.name for e in result}
    for name in sorted(remaining, key=_sort_key):
        result.append(name_to_entity[name])

    return result


# ---------------------------------------------------------------------------
# Filter entities by config topics
# ---------------------------------------------------------------------------


def _filter_by_topics(entities: list[EntityNode], config: dict) -> list[EntityNode]:
    """Filter entities based on config topic_focus / include/exclude."""
    topic_focus = config.get("topic_focus") or config.get("modules")
    exclude_topics = config.get("exclude_topics", [])

    if not topic_focus and not exclude_topics:
        return entities

    # Collect all focus entity names from config modules
    focus_names: set[str] = set()
    if isinstance(topic_focus, list):
        for item in topic_focus:
            if isinstance(item, dict):
                focus_names.update(item.get("focus_entities", []))
            elif isinstance(item, str):
                focus_names.add(item)

    # If focus names specified, keep only matching + their prerequisites
    if focus_names:
        name_set = {e.name for e in entities}
        keep_names = set(focus_names)
        # Add prerequisites of focused entities
        for e in entities:
            if e.name in keep_names:
                for prereq in e.prerequisites:
                    if prereq in name_set:
                        keep_names.add(prereq)
        entities = [e for e in entities if e.name in keep_names]

    # Remove excluded
    if exclude_topics:
        exclude_lower = {t.lower() for t in exclude_topics}
        entities = [e for e in entities if e.name.lower() not in exclude_lower]

    return entities


# ---------------------------------------------------------------------------
# Group entities into modules
# ---------------------------------------------------------------------------


def _estimate_duration(entity_count: int) -> int:
    """Estimate module duration in minutes based on entity count.

    Heuristic: ~1.5 min per entity (explanation + example + transition).
    """
    raw = int(entity_count * 1.5)
    return max(MODULE_MIN_MINUTES, min(MODULE_MAX_MINUTES, raw))


def _dominant_bloom(entities: list[EntityNode]) -> str:
    """Return the highest Bloom level among entities."""
    if not entities:
        return "understand"
    max_idx = 0
    for e in entities:
        idx = BLOOM_ORDER.index(e.bloom_level) if e.bloom_level in BLOOM_ORDER else 1
        max_idx = max(max_idx, idx)
    return BLOOM_ORDER[max_idx]


def _group_into_modules(
    sorted_entities: list[EntityNode],
    config: dict,
) -> list[ModuleSpec]:
    """Group topologically sorted entities into modules.

    Respects cognitive load limits:
    - Max 7 entities per module
    - Max 3 new concepts per module
    - At least 1 review concept from previous module
    """
    if not sorted_entities:
        return []

    structure_val = config.get("structure")
    max_modules = (
        config.get("max_modules")
        or (structure_val.get("max_modules", 20) if isinstance(structure_val, dict) else None)
        or 20
    )

    modules: list[ModuleSpec] = []
    seen_entities: set[str] = set()
    current_entities: list[EntityNode] = []
    current_new: list[str] = []
    current_review: list[str] = []

    def _flush_module():
        if not current_entities:
            return
        idx = len(modules)
        entities_for_module = list(current_entities)
        module = ModuleSpec(
            order_index=idx,
            title="",  # will be generated below
            entities=[e.name for e in entities_for_module],
            new_entities=list(current_new),
            review_entities=list(current_review),
            bloom_target=_dominant_bloom(entities_for_module),
            estimated_duration_min=_estimate_duration(len(entities_for_module)),
            gagne_sections=list(GAGNE_SECTIONS),
            transition_hints=[],
            focus_entity_ids=[cid for e in entities_for_module for cid in e.chunk_ids],
        )
        modules.append(module)

    for entity in sorted_entities:
        is_new = entity.name not in seen_entities

        # Check if we need to start a new module
        should_flush = False
        if len(current_entities) >= MAX_ENTITIES_PER_MODULE:
            should_flush = True
        elif is_new and len(current_new) >= MAX_NEW_CONCEPTS_PER_MODULE:
            should_flush = True

        if should_flush:
            _flush_module()
            current_entities = []
            current_new = []
            current_review = []

            # Add review entity from previous module
            if modules and modules[-1].entities:
                review_name = modules[-1].entities[-1]
                review_entity = next((e for e in sorted_entities if e.name == review_name), None)
                if review_entity:
                    current_entities.append(review_entity)
                    current_review.append(review_name)

        current_entities.append(entity)
        if is_new:
            current_new.append(entity.name)
            seen_entities.add(entity.name)
        else:
            current_review.append(entity.name)

    # Flush remaining
    _flush_module()

    # Trim to max_modules if needed
    if len(modules) > max_modules:
        modules = modules[:max_modules]

    return modules


# ---------------------------------------------------------------------------
# Generate module titles and transition hints
# ---------------------------------------------------------------------------


def _build_modules_from_chapters(
    chapters: list[dict],
    all_entities: list[EntityNode],
    all_relations: list[dict],
    config: dict,
) -> list[ModuleSpec]:
    """Build modules using chapters from config as the skeleton.

    For each chapter, keyword-match entities by comparing entity name + definition
    against chapter title + learning_objectives. Entities assigned to the chapter
    with the highest match score, capped at MAX_ENTITIES_PER_MODULE.
    """
    if not chapters or not all_entities:
        return []

    # Build keyword sets per chapter (lowercase, split on whitespace)
    chapter_keywords: list[set[str]] = []
    for ch in chapters:
        words: set[str] = set()
        title = ch.get("title", "")
        for w in title.lower().split():
            if len(w) > 2:
                words.add(w)
        for obj in ch.get("learning_objectives", []):
            for w in obj.lower().split():
                if len(w) > 2:
                    words.add(w)
        chapter_keywords.append(words)

    # Score each entity against each chapter
    entity_assignments: dict[int, list[tuple[EntityNode, int]]] = defaultdict(list)
    assigned_entities: set[str] = set()

    for entity in all_entities:
        entity_words: set[str] = set()
        for w in entity.name.lower().split():
            if len(w) > 2:
                entity_words.add(w)
        for w in entity.definition.lower().split():
            if len(w) > 2:
                entity_words.add(w)

        best_chapter = -1
        best_score = 0
        for ch_idx, ch_words in enumerate(chapter_keywords):
            score = len(entity_words & ch_words)
            if score > best_score:
                best_score = score
                best_chapter = ch_idx

        if best_chapter >= 0 and best_score > 0:
            entity_assignments[best_chapter].append((entity, best_score))
            assigned_entities.add(entity.name)

    # Sort entities per chapter by score desc, then importance (relation_count)
    for ch_idx in entity_assignments:
        entity_assignments[ch_idx].sort(key=lambda x: (-x[1], -x[0].relation_count))

    # Build modules, capped at MAX_ENTITIES_PER_MODULE
    modules: list[ModuleSpec] = []
    all_module_entities: list[list[EntityNode]] = []

    for ch_idx, chapter in enumerate(chapters):
        assigned = entity_assignments.get(ch_idx, [])
        module_entities = [e for e, _score in assigned[:MAX_ENTITIES_PER_MODULE]]
        all_module_entities.append(module_entities)

        entity_names = [e.name for e in module_entities]
        module = ModuleSpec(
            order_index=ch_idx,
            title=chapter.get("title", f"Chapter {ch_idx + 1}"),
            entities=entity_names,
            new_entities=entity_names,  # all new in chapter-based mode
            review_entities=[],
            bloom_target=_dominant_bloom(module_entities) if module_entities else "understand",
            estimated_duration_min=_estimate_duration(max(len(module_entities), 3)),
            gagne_sections=list(GAGNE_SECTIONS),
            transition_hints=[],
            focus_entity_ids=[cid for e in module_entities for cid in e.chunk_ids],
        )

        module.learning_objectives = chapter.get("learning_objectives", [])
        modules.append(module)

    # Distribute orphan entities to modules with room
    orphans = [e for e in all_entities if e.name not in assigned_entities]
    orphans.sort(key=lambda e: -e.relation_count)
    for entity in orphans:
        # Find module with fewest entities that still has room
        best_idx = -1
        best_count = MAX_ENTITIES_PER_MODULE + 1
        for i, mod_entities in enumerate(all_module_entities):
            if len(mod_entities) < MAX_ENTITIES_PER_MODULE and len(mod_entities) < best_count:
                best_count = len(mod_entities)
                best_idx = i
        if best_idx >= 0:
            all_module_entities[best_idx].append(entity)
            modules[best_idx].entities.append(entity.name)
            modules[best_idx].new_entities.append(entity.name)
            modules[best_idx].focus_entity_ids.extend(entity.chunk_ids)

    return modules


def _generate_titles(modules: list[ModuleSpec]) -> None:
    """Generate descriptive module titles from entity names."""
    for i, module in enumerate(modules):
        if module.entities:
            # Use top 2-3 entity names to form a title
            key_names = module.new_entities[:3] if module.new_entities else module.entities[:3]
            # Capitalize and join
            formatted = [name.replace("_", " ").title() for name in key_names]
            if len(formatted) == 1:
                module.title = formatted[0]
            elif len(formatted) == 2:
                module.title = f"{formatted[0]} e {formatted[1]}"
            else:
                module.title = f"{formatted[0]}, {formatted[1]} e {formatted[2]}"
        else:
            module.title = f"Module {i + 1}"


def _generate_transition_hints(modules: list[ModuleSpec]) -> None:
    """Generate cross-module transition hints for the content generator."""
    seen_in_module: dict[str, int] = {}  # entity_name → first module index

    for module in modules:
        for entity_name in module.entities:
            if entity_name not in seen_in_module:
                seen_in_module[entity_name] = module.order_index

    for module in modules:
        if module.order_index == 0:
            continue

        for entity_name in module.review_entities:
            first_module = seen_in_module.get(entity_name, 0)
            if first_module < module.order_index:
                module.transition_hints.append(
                    f"Review '{entity_name.replace('_', ' ')}' from module {first_module + 1}"
                )

        for entity_name in module.new_entities:
            module.transition_hints.append(
                f"Introduce '{entity_name.replace('_', ' ')}' as a new concept"
            )


# ---------------------------------------------------------------------------
# Cross-module validation
# ---------------------------------------------------------------------------


def _validate_structure(
    modules: list[ModuleSpec],
    all_entities: list[EntityNode],
    config: dict,
) -> list[str]:
    """Validate the generated structure. Returns list of warnings."""
    warnings: list[str] = []

    # Check entity coverage
    covered = {name for m in modules for name in m.entities}
    uncovered = [e.name for e in all_entities if e.name not in covered]
    if uncovered and len(uncovered) <= 10:
        warnings.append(f"{len(uncovered)} entities not covered: {', '.join(uncovered[:5])}")
    elif uncovered:
        warnings.append(f"{len(uncovered)} entities not covered in any module")

    # Check Bloom progression
    for i in range(1, len(modules)):
        prev_bloom = (
            BLOOM_ORDER.index(modules[i - 1].bloom_target)
            if modules[i - 1].bloom_target in BLOOM_ORDER
            else 1
        )
        curr_bloom = (
            BLOOM_ORDER.index(modules[i].bloom_target)
            if modules[i].bloom_target in BLOOM_ORDER
            else 1
        )
        if curr_bloom < prev_bloom - 1:
            warnings.append(
                f"Module {i + 1} ({modules[i].bloom_target}) is significantly below "
                f"module {i} ({modules[i - 1].bloom_target}) in Bloom progression"
            )

    # Check duration bounds
    target_total = config.get("duration_total_min", 0)
    if target_total > 0:
        actual_total = sum(m.estimated_duration_min for m in modules)
        deviation = abs(actual_total - target_total) / target_total
        if deviation > 0.3:
            warnings.append(
                f"Total estimated duration ({actual_total} min) deviates "
                f">30% from target ({target_total} min)"
            )

    return warnings


# ---------------------------------------------------------------------------
# Fallback: build modules from config when no KG data
# ---------------------------------------------------------------------------


def _build_modules_from_config(config: dict, material_type: str) -> list[dict]:
    """Build a simple module structure from config fields when no documents/KG exist.

    Handles module_structure (explicit), topics/modules arrays, or creates
    a single module as last resort.
    """
    # 1. Explicit module_structure (course-style config)
    config_modules = config.get("module_structure", [])
    if config_modules:
        modules_out = []
        for i, cm in enumerate(config_modules):
            modules_out.append(
                {
                    "order_index": i,
                    "title": cm.get("title", f"Module {i + 1}"),
                    "description": ", ".join(cm.get("key_content_points", [])),
                    "learning_objectives": cm.get("learning_objectives", []),
                    "key_content_points": cm.get("key_content_points", []),
                    "estimated_duration_min": cm.get("duration_minutes", 8),
                    "entities": [],
                    "focus_entity_ids": [],
                    "transition_hint": "",
                }
            )
        return modules_out

    # 2. Topics/modules list from config (common in flashcards, slides, quiz)
    topics = (
        config.get("modules")
        or config.get("topic_focus")
        or config.get("content_focus")
        or config.get("content_scope")
        or config.get("topics")
        or config.get("root_topics")
    )
    if isinstance(topics, list) and topics:
        modules_out = []
        for i, topic in enumerate(topics):
            if isinstance(topic, dict):
                title = (
                    topic.get("title")
                    or topic.get("module_name")
                    or topic.get("name")
                    or topic.get("topic", f"Section {i + 1}")
                )
                desc = topic.get("description", "")
            else:
                title = str(topic)
                desc = ""
            modules_out.append(
                {
                    "order_index": i,
                    "title": title,
                    "description": desc,
                    "learning_objectives": [],
                    "key_content_points": [],
                    "estimated_duration_min": 5,
                    "entities": [],
                    "focus_entity_ids": [],
                    "transition_hint": "",
                }
            )
        return modules_out

    # 3. Single-module fallback — use the material type and config summary
    title_map = {
        "flashcards": "Flashcard Set",
        "quiz": "Quiz",
        "slides": "Presentation",
        "checklist": "Checklist",
        "map": "Concept Map",
        "course": "Course Content",
    }
    title = config.get("title") or title_map.get(material_type, "Content")
    objectives = config.get("objectives") or config.get("learning_objective") or ""
    if isinstance(objectives, list):
        objectives = "; ".join(objectives)

    return [
        {
            "order_index": 0,
            "title": title,
            "description": objectives,
            "learning_objectives": [objectives] if objectives else [],
            "key_content_points": [],
            "estimated_duration_min": 5,
            "entities": [],
            "focus_entity_ids": [],
            "transition_hint": "",
        }
    ]


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


async def build_structure(
    db: AsyncSession,
    material_id: uuid.UUID,
) -> dict:
    """Build the module structure for a material.

    Returns the proposed_structure dict to be stored on the Material record.
    """
    # Load material and its config
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")

    config = material.config or {}

    # Use user-selected documents if available, else all project documents
    if material.source_document_ids:
        document_ids = list(material.source_document_ids)
    else:
        stmt = select(ProjectDocument.document_id).where(
            ProjectDocument.project_id == material.project_id
        )
        result = await db.execute(stmt)
        document_ids = [row[0] for row in result.all()]

    if not document_ids:
        # No documents — build structure from config
        modules_out = _build_modules_from_config(config, material.material_type)
        if modules_out:
            proposed = {
                "modules": modules_out,
                "warnings": [],
                "entity_count": 0,
                "total_estimated_duration_min": sum(
                    m["estimated_duration_min"] for m in modules_out
                ),
            }
            material.proposed_structure = proposed
            material.status = "awaiting_approval"
            material.module_count = len(modules_out)
            material.total_duration_minutes = proposed["total_estimated_duration_min"]
            await db.commit()
            return proposed
        return {
            "modules": [],
            "warnings": ["No documents found in project"],
            "entity_count": 0,
        }

    # Load KG data
    all_entities, all_relations = await _load_kg_data(document_ids)

    if not all_entities:
        return {
            "modules": [],
            "warnings": ["No entities found in knowledge graph"],
            "entity_count": 0,
        }

    # Filter by config topics
    filtered = _filter_by_topics(all_entities, config)

    # Chapter-based or legacy grouping
    chapters = config.get("chapters", [])
    if chapters:
        # Chapter-based: use chapters as module skeleton, map entities via keyword matching
        modules = _build_modules_from_chapters(chapters, filtered, all_relations, config)
        # Transition hints still useful
        _generate_transition_hints(modules)
    else:
        # Legacy path: blind entity grouping (backward compatibility)
        sorted_entities = _topological_sort(filtered)
        modules = _group_into_modules(sorted_entities, config)
        _generate_titles(modules)
        _generate_transition_hints(modules)

    # Validate
    warnings = _validate_structure(modules, filtered, config)

    # Build result
    proposed_structure = {
        "modules": [m.to_dict() for m in modules],
        "warnings": warnings,
        "entity_count": len(filtered),
        "total_estimated_duration_min": sum(m.estimated_duration_min for m in modules),
    }

    # Save to material
    material.proposed_structure = proposed_structure
    material.status = "awaiting_approval"
    material.module_count = len(modules)
    material.total_duration_minutes = proposed_structure["total_estimated_duration_min"]
    await db.commit()

    logger.info(
        "Structure built for material %s: %d modules, %d entities, %d min",
        material_id,
        len(modules),
        len(filtered),
        proposed_structure["total_estimated_duration_min"],
    )

    return proposed_structure
