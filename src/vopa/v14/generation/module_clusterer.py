"""Phase 2: Module Clustering - Algorithmic, zero LLM calls."""

import logging
from collections import defaultdict
from typing import Optional

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.blueprint import ResolvedScope
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.enums import BloomLevel, EntityType, RelationType

logger = logging.getLogger(__name__)


class TopicGroup:
    """A group of related entities within a module cluster.

    Entity grouping reduces the number of beat groups in the skeleton.
    Each TopicGroup becomes one teach+example+check beat triplet.
    """

    def __init__(
        self,
        entity_ids: list[str],
        topic_label: str = "",
        dominant_bloom: BloomLevel = BloomLevel.UNDERSTAND,
    ) -> None:
        self.entity_ids: list[str] = entity_ids
        self.topic_label: str = topic_label
        self.dominant_bloom: BloomLevel = dominant_bloom


class ModuleCluster:
    """A cluster of entities that form a module."""

    def __init__(self) -> None:
        self.entity_ids: list[str] = []
        self.bloom_level: BloomLevel = BloomLevel.REMEMBER
        self.prerequisite_cluster_ids: list[int] = []
        self.topic_groups: list[TopicGroup] = []


class ModuleClusterer:
    """Clusters entities into modules using community detection.

    Algorithmic — zero LLM calls.
    Uses a simplified Louvain-like approach based on entity relations.
    """

    def __init__(self, ckb: CompanyKnowledgeBase) -> None:
        self.ckb = ckb

    def cluster(
        self,
        resolved_scope: ResolvedScope,
        config: CourseConfig,
    ) -> list[ModuleCluster]:
        """Cluster entities into modules.

        Steps:
        1. Build adjacency from relations among included entities
        2. Greedy community detection (simplified Louvain)
        3. Constrain to max_modules
        4. Assign Bloom levels per cluster
        """
        entity_ids = resolved_scope.included_entity_ids
        max_modules = config.structure.max_modules

        if not entity_ids:
            return []

        # If few entities, one per module (up to max)
        if len(entity_ids) <= max_modules:
            clusters = []
            for eid in entity_ids:
                c = ModuleCluster()
                c.entity_ids = [eid]
                clusters.append(c)
            self._assign_prerequisites(clusters)
            clusters = self._topological_sort(clusters)
            self._assign_bloom_levels(clusters, config)
            clusters = self._sort_clusters_by_bloom(clusters)
            return clusters

        # Build adjacency graph
        adjacency = self._build_adjacency(entity_ids)

        # Community detection
        communities = self._detect_communities(entity_ids, adjacency, max_modules)

        # Create clusters
        clusters: list[ModuleCluster] = []
        for community in communities:
            c = ModuleCluster()
            c.entity_ids = sorted(community)
            clusters.append(c)

        # Assign prerequisites first (needed for topological sort)
        self._assign_prerequisites(clusters)

        # Sort by prerequisites (topological order)
        clusters = self._topological_sort(clusters)

        # Assign Bloom levels AFTER topological sort so that position-based
        # progression reflects the final module order (M1 lower, Mn higher).
        self._assign_bloom_levels(clusters, config)

        # Final: stable-sort by bloom_level to guarantee pedagogical progression
        # (concepts before procedures). Respects hard prerequisites.
        clusters = self._sort_clusters_by_bloom(clusters)

        logger.info(f"Clustered {len(entity_ids)} entities into {len(clusters)} modules")
        return clusters

    # Maximum number of topic groups per module cluster.
    # Each group generates 2-3 beats (teach + example/demo + check).
    MAX_TOPIC_GROUPS = 5

    # Minimum entities per group before absorption.
    MIN_ENTITIES_PER_GROUP = 2

    # Maximum entities per group.
    MAX_ENTITIES_PER_GROUP = 5

    def group_into_topics(
        self,
        cluster: ModuleCluster,
        config: Optional[CourseConfig] = None,
    ) -> list[TopicGroup]:
        """Group entities within a cluster into topic groups.

        Uses CKB relations (part_of, related_to, example_of) to cluster
        related entities. Each group gets a single set of beats.

        Args:
            cluster: The module cluster to group.
            config: Course configuration for multi-factor Bloom scoring.

        Returns list of TopicGroup, each with 1-MAX_ENTITIES_PER_GROUP entity IDs.
        Primary (most connected) entity is first in each group.
        """
        entity_ids = list(cluster.entity_ids)
        if not entity_ids:
            return []

        # Build adjacency from relations
        neighbors: dict[str, set[str]] = {eid: set() for eid in entity_ids}
        entity_set = set(entity_ids)

        for eid in entity_ids:
            for rel in self.ckb.get_relations_for_entity(eid):
                other = (
                    rel.target_entity_id
                    if rel.source_entity_id == eid
                    else rel.source_entity_id
                )
                if other in entity_set:
                    neighbors[eid].add(other)
                    neighbors[other].add(eid)

        # Greedy grouping: start from ungrouped entities, absorb neighbors
        grouped: set[str] = set()
        raw_groups: list[list[str]] = []

        # Sort entities by number of relations (most connected first)
        sorted_eids = sorted(entity_ids, key=lambda e: len(neighbors[e]), reverse=True)

        for eid in sorted_eids:
            if eid in grouped:
                continue

            group = [eid]
            grouped.add(eid)

            # Add connected ungrouped neighbors (up to MAX-1 more)
            for neighbor in sorted(neighbors[eid], key=lambda n: len(neighbors[n]), reverse=True):
                if neighbor not in grouped and len(group) < self.MAX_ENTITIES_PER_GROUP:
                    group.append(neighbor)
                    grouped.add(neighbor)

            raw_groups.append(group)

        # If too many groups, merge smallest into nearest
        while len(raw_groups) > self.MAX_TOPIC_GROUPS:
            raw_groups.sort(key=len)
            smallest = raw_groups.pop(0)
            # Merge into the group with most shared relations
            best_target = 0
            best_score = -1
            for idx, g in enumerate(raw_groups):
                g_set = set(g)
                score = sum(1 for e in smallest for n in neighbors.get(e, set()) if n in g_set)
                if score > best_score:
                    best_score = score
                    best_target = idx
            raw_groups[best_target].extend(smallest)

        # Absorb isolated single-entity groups into nearest if >1 group exists
        if len(raw_groups) > 1:
            absorbed: list[list[str]] = []
            multi_groups: list[list[str]] = []
            for g in raw_groups:
                if len(g) < self.MIN_ENTITIES_PER_GROUP:
                    absorbed.append(g)
                else:
                    multi_groups.append(g)

            if multi_groups and absorbed:
                for single in absorbed:
                    best_target = 0
                    best_score = -1
                    for idx, mg in enumerate(multi_groups):
                        mg_set = set(mg)
                        score = sum(1 for e in single for n in neighbors.get(e, set()) if n in mg_set)
                        if score > best_score:
                            best_score = score
                            best_target = idx
                    multi_groups[best_target].extend(single)
                raw_groups = multi_groups
            # If all groups are single-entity (no multi_groups), keep as-is

        # Convert to TopicGroup objects
        topic_groups: list[TopicGroup] = []
        total_groups = len(raw_groups)
        for group_index, group_eids in enumerate(raw_groups):
            # Determine topic label from primary entity
            primary = self.ckb.get_entity(group_eids[0])
            label = primary.canonical_name if primary else group_eids[0]
            if len(group_eids) > 1:
                second = self.ckb.get_entity(group_eids[1])
                if second:
                    label = f"{label} e {second.canonical_name}"

            # Determine dominant Bloom from entity types (multi-factor)
            bloom = self._bloom_for_group(
                group_eids,
                group_index=group_index,
                total_groups=total_groups,
                config=config,
            )

            # Propagate cluster-level bloom as floor
            bloom_order = list(BloomLevel)
            if bloom_order.index(bloom) < bloom_order.index(cluster.bloom_level):
                bloom = cluster.bloom_level

            topic_groups.append(TopicGroup(
                entity_ids=group_eids,
                topic_label=label,
                dominant_bloom=bloom,
            ))

        # Store on cluster for downstream access
        cluster.topic_groups = topic_groups
        return topic_groups

    def _bloom_for_group(
        self,
        entity_ids: list[str],
        group_index: int = 0,
        total_groups: int = 1,
        config: Optional[CourseConfig] = None,
    ) -> BloomLevel:
        """Determine Bloom level for a topic group using multi-factor scoring.

        Factors (weighted):
        1. Entity type (40%) -- from ENTITY_TYPE_BLOOM_MAP + base_type fallback
        2. Position (20%) -- later groups get +1 level
        3. Output format (20%) -- constrained to profile's bloom_range
        4. Difficulty (20%) -- course difficulty caps max level
        """
        bloom_order = list(BloomLevel)

        # Factor 1: Entity type (40%)
        type_bloom = self._bloom_from_entity_type(entity_ids)
        type_idx = bloom_order.index(type_bloom)

        # Factor 2: Position (20%) -- later groups progress through bloom levels
        position_idx = type_idx
        if total_groups > 1 and group_index > 0:
            remaining = len(bloom_order) - 1 - type_idx
            fraction = group_index / (total_groups - 1)
            advance = round(fraction * remaining)
            position_idx = min(type_idx + advance, len(bloom_order) - 1)

        # Factor 3: Output format bloom_range (20%)
        format_idx = type_idx
        if config:
            from vopa.v14.generation.output_profiles import get_profile

            profile = get_profile(config.output_format)
            bloom_range = profile.get("bloom_range", [])
            if bloom_range:
                # bloom_range is a list like ["remember", "understand", "apply"]
                range_indices = []
                for b_str in bloom_range:
                    try:
                        range_indices.append(bloom_order.index(BloomLevel(b_str)))
                    except (ValueError, KeyError):
                        pass
                if range_indices:
                    min_idx = min(range_indices)
                    max_idx = max(range_indices)
                    format_idx = max(min_idx, min(type_idx, max_idx))

        # Factor 4: Difficulty cap (20%)
        difficulty_idx = type_idx
        if config:
            difficulty_caps = {
                "base": bloom_order.index(BloomLevel.APPLY),
                "intermediate": bloom_order.index(BloomLevel.ANALYZE),
                "advanced": bloom_order.index(BloomLevel.EVALUATE),
            }
            difficulty = (
                config.structure.difficulty.value
                if hasattr(config.structure.difficulty, "value")
                else str(config.structure.difficulty)
            )
            cap = difficulty_caps.get(difficulty, len(bloom_order) - 1)
            difficulty_idx = min(type_idx, cap)

        # Weighted average
        weighted = (
            type_idx * 0.4
            + position_idx * 0.2
            + format_idx * 0.2
            + difficulty_idx * 0.2
        )
        final_idx = min(round(weighted), len(bloom_order) - 1)

        # Hard clamp: difficulty cap is a ceiling, not just a factor
        if config:
            difficulty_caps = {
                "base": bloom_order.index(BloomLevel.APPLY),
                "intermediate": bloom_order.index(BloomLevel.ANALYZE),
                "advanced": bloom_order.index(BloomLevel.EVALUATE),
            }
            difficulty = (
                config.structure.difficulty.value
                if hasattr(config.structure.difficulty, "value")
                else str(config.structure.difficulty)
            )
            cap = difficulty_caps.get(difficulty, len(bloom_order) - 1)
            final_idx = min(final_idx, cap)

        return bloom_order[final_idx]

    def _bloom_from_entity_type(self, entity_ids: list[str]) -> BloomLevel:
        """Get Bloom from dominant entity type, with base_type fallback for custom types."""
        override_counts: dict[BloomLevel, int] = defaultdict(int)
        type_counts: dict[str, int] = defaultdict(int)

        for eid in entity_ids:
            entity = self.ckb.get_entity(eid)
            if not entity:
                continue

            override = getattr(entity, "bloom_level", None)
            if override:
                try:
                    override_bloom = override if isinstance(override, BloomLevel) else BloomLevel(str(override))
                    override_counts[override_bloom] += 1
                    continue
                except Exception:
                    pass

            if entity.entity_type:
                etype = (
                    entity.entity_type.value
                    if hasattr(entity.entity_type, "value")
                    else str(entity.entity_type)
                )
                type_counts[etype] += 1

        if override_counts:
            return max(override_counts, key=override_counts.get)

        if not type_counts:
            return BloomLevel.UNDERSTAND

        dominant_type = max(type_counts, key=type_counts.get)

        # Try standard ENTITY_TYPE_BLOOM_MAP first
        try:
            et = EntityType(dominant_type)
            bloom = self.ENTITY_TYPE_BLOOM_MAP.get(et)
            if bloom:
                return bloom
        except ValueError:
            pass

        # Fallback: look up base_type from CKB entity_type_definitions
        base_type_map = {
            "term": BloomLevel.REMEMBER,
            "concept": BloomLevel.UNDERSTAND,
            "procedure": BloomLevel.APPLY,
            "metric": BloomLevel.ANALYZE,
            "policy": BloomLevel.EVALUATE,
        }
        for defn in self.ckb.entity_type_definitions:
            if defn.name == dominant_type:
                return base_type_map.get(defn.base_type, BloomLevel.UNDERSTAND)

        return BloomLevel.UNDERSTAND

    def _build_adjacency(self, entity_ids: list[str]) -> dict[str, set[str]]:
        """Build adjacency graph from relations."""
        adj: dict[str, set[str]] = defaultdict(set)
        entity_set = set(entity_ids)

        for relation in self.ckb.relations.values():
            src = relation.source_entity_id
            tgt = relation.target_entity_id
            if src in entity_set and tgt in entity_set:
                adj[src].add(tgt)
                adj[tgt].add(src)

        return adj

    def _detect_communities(
        self,
        entity_ids: list[str],
        adjacency: dict[str, set[str]],
        max_communities: int,
    ) -> list[list[str]]:
        """Community detection using Louvain algorithm.

        Falls back to greedy merging if Louvain produces more
        clusters than max_modules.
        """
        try:
            return self._detect_communities_louvain(
                entity_ids, adjacency, max_communities
            )
        except Exception:
            logger.warning("Louvain failed, falling back to greedy merge")
            return self._detect_communities_greedy(
                entity_ids, adjacency, max_communities
            )

    def _detect_communities_louvain(
        self,
        entity_ids: list[str],
        adjacency: dict[str, set[str]],
        max_communities: int,
    ) -> list[list[str]]:
        """Use networkx Louvain community detection."""
        import networkx as nx
        from networkx.algorithms.community import louvain_communities

        # Build networkx graph
        G = nx.Graph()
        G.add_nodes_from(entity_ids)
        for eid, neighbors in adjacency.items():
            for neighbor in neighbors:
                if eid in G and neighbor in G:
                    G.add_edge(eid, neighbor)

        # Run Louvain
        communities_sets = louvain_communities(G, seed=42)
        communities = [sorted(c) for c in communities_sets]

        # If Louvain produces more clusters than max, merge smallest
        while len(communities) > max_communities:
            communities = self._merge_smallest(communities, adjacency)

        return communities

    def _detect_communities_greedy(
        self,
        entity_ids: list[str],
        adjacency: dict[str, set[str]],
        max_communities: int,
    ) -> list[list[str]]:
        """Greedy community detection fallback.

        Start with each entity in its own community,
        merge the two most connected until we reach max_communities.
        """
        communities: list[set[str]] = [{eid} for eid in entity_ids]

        while len(communities) > max_communities:
            best_pair = (0, 1)
            best_score = -1

            for i in range(len(communities)):
                for j in range(i + 1, len(communities)):
                    score = self._connection_score(communities[i], communities[j], adjacency)
                    if score > best_score:
                        best_score = score
                        best_pair = (i, j)

            i, j = best_pair
            merged = communities[i] | communities[j]
            communities = [
                c for idx, c in enumerate(communities) if idx != i and idx != j
            ]
            communities.append(merged)

        return [sorted(c) for c in communities]

    def _merge_smallest(
        self,
        communities: list[list[str]],
        adjacency: dict[str, set[str]],
    ) -> list[list[str]]:
        """Merge the two smallest communities."""
        if len(communities) <= 1:
            return communities

        # Find the two smallest
        sizes = [(len(c), i) for i, c in enumerate(communities)]
        sizes.sort()
        idx_a = sizes[0][1]
        idx_b = sizes[1][1]

        # Merge
        merged = communities[idx_a] + communities[idx_b]
        result = [
            c for i, c in enumerate(communities) if i != idx_a and i != idx_b
        ]
        result.append(sorted(merged))
        return result

    def _connection_score(
        self, c1: set[str], c2: set[str], adjacency: dict[str, set[str]]
    ) -> int:
        """Score the connection between two communities."""
        score = 0
        for eid in c1:
            for neighbor in adjacency.get(eid, set()):
                if neighbor in c2:
                    score += 1
        return score

    # Maps entity type → recommended Bloom level based on pedagogical alignment.
    ENTITY_TYPE_BLOOM_MAP: dict[EntityType, BloomLevel] = {
        EntityType.TERM: BloomLevel.REMEMBER,
        EntityType.CONCEPT: BloomLevel.UNDERSTAND,
        EntityType.PROCEDURE: BloomLevel.APPLY,
        EntityType.TOOL: BloomLevel.APPLY,
        EntityType.ROLE: BloomLevel.UNDERSTAND,
        EntityType.POLICY: BloomLevel.EVALUATE,
        EntityType.METRIC: BloomLevel.ANALYZE,
        EntityType.REFERENCE: BloomLevel.REMEMBER,
        EntityType.PERSON: BloomLevel.REMEMBER,
        EntityType.WORK: BloomLevel.REMEMBER,
        EntityType.GENRE: BloomLevel.UNDERSTAND,
        EntityType.MOVEMENT: BloomLevel.UNDERSTAND,
        EntityType.EVENT: BloomLevel.REMEMBER,
        EntityType.INSTITUTION: BloomLevel.UNDERSTAND,
        EntityType.PLACE: BloomLevel.REMEMBER,
    }

    def _assign_bloom_levels(
        self, clusters: list[ModuleCluster], config: CourseConfig
    ) -> None:
        """Assign Bloom levels to clusters based on entity types + module position.

        Primary: derive from the dominant entity type in the cluster.
        Secondary: module position boost — later modules progress to higher Bloom.
        Fallback: position-based assignment when entity types are unavailable.
        """
        bloom_order = list(BloomLevel)
        max_level = config.structure.max_bloom_level
        max_idx = bloom_order.index(max_level)
        available_levels = bloom_order[: max_idx + 1]

        for i, cluster in enumerate(clusters):
            # Try content-based assignment from entity types
            level = self._bloom_from_entity_types(cluster)

            if level is None:
                # Fallback: position-based
                level_idx = min(
                    int(i / max(len(clusters) - 1, 1) * len(available_levels)),
                    len(available_levels) - 1,
                )
                level = available_levels[level_idx]

            level_idx = bloom_order.index(level)

            # Module position boost: later modules advance toward higher Bloom
            if len(clusters) > 1 and len(available_levels) > 1:
                fraction = i / (len(clusters) - 1)  # 0.0 → 1.0
                remaining = len(available_levels) - 1 - level_idx
                if remaining > 0:
                    advance = round(fraction * remaining * 0.5)
                    level_idx = min(level_idx + advance, len(available_levels) - 1)

            # Clamp to config max
            level_idx = min(level_idx, max_idx)

            cluster.bloom_level = bloom_order[level_idx]

    def _bloom_from_entity_types(
        self, cluster: ModuleCluster
    ) -> Optional[BloomLevel]:
        """Derive Bloom level from the dominant entity type in a cluster.

        Returns None if no entities have a recognized type.
        Uses base_type fallback for custom entity types.
        """
        override_counts: dict[BloomLevel, int] = defaultdict(int)
        type_counts: dict[str, int] = defaultdict(int)
        for eid in cluster.entity_ids:
            entity = self.ckb.get_entity(eid)
            if not entity:
                continue

            override = getattr(entity, "bloom_level", None)
            if override:
                try:
                    override_bloom = override if isinstance(override, BloomLevel) else BloomLevel(str(override))
                    override_counts[override_bloom] += 1
                    continue
                except Exception:
                    pass

            if entity.entity_type:
                etype = (
                    entity.entity_type.value
                    if hasattr(entity.entity_type, "value")
                    else str(entity.entity_type)
                )
                type_counts[etype] += 1

        if override_counts:
            return max(override_counts, key=override_counts.get)

        if not type_counts:
            return None

        dominant_type = max(type_counts, key=type_counts.get)

        # Try standard ENTITY_TYPE_BLOOM_MAP first
        try:
            et = EntityType(dominant_type)
            bloom = self.ENTITY_TYPE_BLOOM_MAP.get(et)
            if bloom:
                return bloom
        except ValueError:
            pass

        # Fallback: look up base_type from CKB entity_type_definitions
        base_type_map = {
            "term": BloomLevel.REMEMBER,
            "concept": BloomLevel.UNDERSTAND,
            "procedure": BloomLevel.APPLY,
            "metric": BloomLevel.ANALYZE,
            "policy": BloomLevel.EVALUATE,
        }
        for defn in self.ckb.entity_type_definitions:
            if defn.name == dominant_type:
                return base_type_map.get(defn.base_type)

        return None

    def _sort_clusters_by_bloom(self, clusters: list[ModuleCluster]) -> list[ModuleCluster]:
        """Stable-sort clusters by bloom_level for pedagogical progression.

        Ensures concept modules (UNDERSTAND) precede procedure modules (APPLY),
        while respecting hard prerequisite constraints. Falls back to the original
        order if any prerequisite would be violated by re-sorting.
        """
        bloom_order = list(BloomLevel)
        n = len(clusters)

        if n <= 1:
            return clusters

        # Stable sort by bloom_level index (lower = earlier)
        sorted_clusters = sorted(
            clusters,
            key=lambda c: bloom_order.index(c.bloom_level),
        )

        # Build position maps to check prerequisite preservation
        orig_id_to_pos = {id(c): i for i, c in enumerate(clusters)}
        sorted_id_to_pos = {id(c): i for i, c in enumerate(sorted_clusters)}

        # Verify every cluster's prerequisites still appear before it
        for c in sorted_clusters:
            for prereq_idx in c.prerequisite_cluster_ids:
                if 0 <= prereq_idx < n:
                    prereq_cluster = clusters[prereq_idx]
                    if sorted_id_to_pos[id(prereq_cluster)] > sorted_id_to_pos[id(c)]:
                        # Prerequisite would be violated — keep original order
                        logger.debug("Bloom sort skipped: prerequisite ordering violated")
                        return clusters

        return sorted_clusters

    def _assign_prerequisites(self, clusters: list[ModuleCluster]) -> None:
        """Assign inter-cluster prerequisites based on entity prerequisites."""
        entity_to_cluster: dict[str, int] = {}
        for i, cluster in enumerate(clusters):
            for eid in cluster.entity_ids:
                entity_to_cluster[eid] = i

        for i, cluster in enumerate(clusters):
            prereq_clusters: set[int] = set()
            for eid in cluster.entity_ids:
                for prereq in self.ckb.get_prerequisites_for(eid):
                    prereq_cluster_idx = entity_to_cluster.get(prereq.id)
                    if prereq_cluster_idx is not None and prereq_cluster_idx != i:
                        prereq_clusters.add(prereq_cluster_idx)
            cluster.prerequisite_cluster_ids = sorted(prereq_clusters)

    def _topological_sort(self, clusters: list[ModuleCluster]) -> list[ModuleCluster]:
        """Sort clusters in topological order based on prerequisites."""
        n = len(clusters)
        in_degree = [0] * n
        adj: dict[int, list[int]] = defaultdict(list)

        for i, cluster in enumerate(clusters):
            for prereq_idx in cluster.prerequisite_cluster_ids:
                if 0 <= prereq_idx < n:
                    adj[prereq_idx].append(i)
                    in_degree[i] += 1

        # Kahn's algorithm
        queue = [i for i in range(n) if in_degree[i] == 0]
        result: list[int] = []

        while queue:
            node = queue.pop(0)
            result.append(node)
            for neighbor in adj[node]:
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    queue.append(neighbor)

        # If cycle, append remaining
        for i in range(n):
            if i not in result:
                result.append(i)

        return [clusters[i] for i in result]
