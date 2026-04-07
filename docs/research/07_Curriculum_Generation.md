# Curriculum Generation Algorithms Research Documentation

## Overview

Curriculum generation transforms a graph of concepts with prerequisite relationships into a structured, pedagogically-valid learning sequence. This involves topological sorting, module grouping, difficulty progression, and coherence optimization.

## Core Algorithms

### 1. Topological Sorting (Kahn's Algorithm)

The foundation of curriculum ordering - ensures prerequisites are taught before dependent concepts.

```python
from collections import deque
from typing import List, Dict, Set
import networkx as nx

def kahns_topological_sort(graph: nx.DiGraph) -> List[str]:
    """
    Kahn's algorithm for topological sorting.
    Returns concepts in valid learning order.

    Time complexity: O(V + E)
    Space complexity: O(V)
    """
    # Calculate in-degree for each node
    in_degree = {node: graph.in_degree(node) for node in graph.nodes()}

    # Queue of nodes with no incoming edges (no prerequisites)
    queue = deque([node for node, deg in in_degree.items() if deg == 0])

    result = []

    while queue:
        # Get next node with no remaining prerequisites
        node = queue.popleft()
        result.append(node)

        # Remove this node's edges and update in-degrees
        for neighbor in graph.successors(node):
            in_degree[neighbor] -= 1
            if in_degree[neighbor] == 0:
                queue.append(neighbor)

    # Check for cycles
    if len(result) != len(graph.nodes()):
        raise ValueError("Graph contains cycles - invalid prerequisite structure")

    return result


def topological_sort_with_levels(graph: nx.DiGraph) -> Dict[int, List[str]]:
    """
    Group concepts by their topological level.
    Concepts at the same level can be taught in parallel.
    """
    levels = {}
    in_degree = {node: graph.in_degree(node) for node in graph.nodes()}

    current_level = 0
    current_nodes = [node for node, deg in in_degree.items() if deg == 0]

    while current_nodes:
        levels[current_level] = current_nodes
        next_nodes = []

        for node in current_nodes:
            for neighbor in graph.successors(node):
                in_degree[neighbor] -= 1
                if in_degree[neighbor] == 0:
                    next_nodes.append(neighbor)

        current_nodes = next_nodes
        current_level += 1

    return levels
```

### 2. PageRank for Concept Importance

PageRank identifies foundational concepts that are prerequisites for many others.

```python
import numpy as np

def concept_pagerank(
    graph: nx.DiGraph,
    damping: float = 0.85,
    max_iterations: int = 100,
    tolerance: float = 1e-6
) -> Dict[str, float]:
    """
    Calculate PageRank for concepts.
    Higher scores indicate more foundational concepts.

    Note: For prerequisite graphs, we reverse the direction
    since foundational concepts are pointed TO, not FROM.
    """
    # Reverse graph for prerequisite semantics
    reversed_graph = graph.reverse()

    nodes = list(reversed_graph.nodes())
    n = len(nodes)
    node_to_idx = {node: i for i, node in enumerate(nodes)}

    # Initialize scores uniformly
    scores = np.ones(n) / n

    # Build transition matrix
    out_degree = np.array([reversed_graph.out_degree(node) for node in nodes])
    out_degree[out_degree == 0] = 1  # Avoid division by zero

    for _ in range(max_iterations):
        new_scores = np.ones(n) * (1 - damping) / n

        for i, node in enumerate(nodes):
            for pred in reversed_graph.predecessors(node):
                j = node_to_idx[pred]
                new_scores[i] += damping * scores[j] / out_degree[j]

        # Check convergence
        if np.abs(new_scores - scores).sum() < tolerance:
            break

        scores = new_scores

    return {node: float(scores[i]) for i, node in enumerate(nodes)}


def prioritize_by_importance(
    concepts: List[str],
    pagerank_scores: Dict[str, float]
) -> List[str]:
    """
    Within a topological level, order by importance (PageRank).
    More foundational concepts are taught first.
    """
    return sorted(concepts, key=lambda c: pagerank_scores.get(c, 0), reverse=True)
```

### 3. Louvain Community Detection for Module Grouping

Group related concepts into coherent learning modules.

```python
from cdlib import algorithms
import networkx as nx

def detect_learning_modules(
    graph: nx.DiGraph,
    resolution: float = 1.0,
    min_module_size: int = 3
) -> List[Set[str]]:
    """
    Detect topic communities using Louvain algorithm.
    Each community becomes a potential learning module.

    Args:
        graph: Concept prerequisite graph
        resolution: Higher = more, smaller modules
        min_module_size: Minimum concepts per module
    """
    # Convert to undirected for community detection
    undirected = graph.to_undirected()

    # Run Louvain algorithm
    communities = algorithms.louvain(undirected, resolution=resolution)

    # Filter by minimum size
    modules = [
        set(comm) for comm in communities.communities
        if len(comm) >= min_module_size
    ]

    return modules


def hierarchical_module_detection(
    graph: nx.DiGraph,
    max_levels: int = 3
) -> Dict[int, List[Set[str]]]:
    """
    Detect modules at multiple hierarchy levels.
    Level 0: Broad topic areas
    Level 1: Specific topics
    Level 2: Detailed subtopics
    """
    hierarchy = {}
    undirected = graph.to_undirected()

    # Level 0: Coarse communities
    level_0 = algorithms.louvain(undirected, resolution=0.5)
    hierarchy[0] = [set(c) for c in level_0.communities]

    # Recursively detect sub-communities
    for level in range(1, max_levels):
        hierarchy[level] = []

        for parent_community in hierarchy[level - 1]:
            if len(parent_community) > 5:  # Only subdivide larger communities
                subgraph = undirected.subgraph(parent_community)
                sub_communities = algorithms.louvain(subgraph, resolution=1.0 + level * 0.5)

                for sub_c in sub_communities.communities:
                    if len(sub_c) >= 3:
                        hierarchy[level].append(set(sub_c))

    return hierarchy
```

### 4. Leiden Algorithm (Alternative to Louvain)

Leiden provides better community detection with guaranteed connectivity.

```python
from cdlib import algorithms

def detect_modules_leiden(
    graph: nx.DiGraph,
    resolution: float = 1.0
) -> List[Set[str]]:
    """
    Leiden algorithm - improved version of Louvain.
    Guarantees connected communities (Louvain doesn't).
    """
    undirected = graph.to_undirected()

    communities = algorithms.leiden(undirected)

    return [set(c) for c in communities.communities]


COMMUNITY_DETECTION_CONFIG = {
    "algorithm": "leiden",  # Better than Louvain for hierarchies
    "resolution": 1.0,      # Standard modularity
    "min_community_size": 3,
    "max_levels": 5,
    "quality_function": "modularity",
}
```

## Curriculum Structure Generation

### Module Ordering

```python
from dataclasses import dataclass
from typing import List, Optional

@dataclass
class LearningModule:
    """A coherent unit of learning."""
    id: str
    name: str
    concepts: List[str]
    prerequisites: List[str]  # Module IDs
    estimated_duration: float  # Hours
    difficulty_level: int  # 1-5
    learning_objectives: List[str]


class CurriculumBuilder:
    """Build structured curriculum from concept graph."""

    def __init__(self, concept_graph: nx.DiGraph, modules: List[Set[str]]):
        self.graph = concept_graph
        self.raw_modules = modules
        self.learning_modules: List[LearningModule] = []

    def build_curriculum(self) -> List[LearningModule]:
        """
        Build complete curriculum structure.

        Steps:
        1. Convert concept sets to ordered modules
        2. Determine module prerequisites
        3. Calculate durations and difficulty
        4. Order modules topologically
        """
        # Step 1: Create module objects
        for i, concept_set in enumerate(self.raw_modules):
            # Order concepts within module
            subgraph = self.graph.subgraph(concept_set)
            ordered_concepts = self._order_concepts_in_module(subgraph)

            module = LearningModule(
                id=f"M{i+1}",
                name=self._generate_module_name(concept_set),
                concepts=ordered_concepts,
                prerequisites=[],
                estimated_duration=self._estimate_duration(concept_set),
                difficulty_level=self._calculate_difficulty(concept_set),
                learning_objectives=self._generate_objectives(concept_set)
            )
            self.learning_modules.append(module)

        # Step 2: Determine module dependencies
        self._compute_module_prerequisites()

        # Step 3: Order modules
        return self._order_modules()

    def _order_concepts_in_module(self, subgraph: nx.DiGraph) -> List[str]:
        """Order concepts within a module respecting prerequisites."""
        try:
            return list(nx.topological_sort(subgraph))
        except nx.NetworkXUnfeasible:
            # Cycle detected - use heuristic ordering
            return sorted(subgraph.nodes(),
                         key=lambda n: subgraph.in_degree(n))

    def _compute_module_prerequisites(self):
        """Determine which modules depend on other modules."""
        module_concept_map = {
            m.id: set(m.concepts) for m in self.learning_modules
        }

        for module in self.learning_modules:
            module_prereqs = set()

            for concept in module.concepts:
                # Find prerequisites of this concept
                for prereq in self.graph.predecessors(concept):
                    # Find which module contains this prerequisite
                    for other_id, other_concepts in module_concept_map.items():
                        if prereq in other_concepts and other_id != module.id:
                            module_prereqs.add(other_id)

            module.prerequisites = list(module_prereqs)

    def _order_modules(self) -> List[LearningModule]:
        """Order modules respecting inter-module dependencies."""
        # Build module dependency graph
        module_graph = nx.DiGraph()

        for module in self.learning_modules:
            module_graph.add_node(module.id)
            for prereq_id in module.prerequisites:
                module_graph.add_edge(prereq_id, module.id)

        # Topological sort
        try:
            ordered_ids = list(nx.topological_sort(module_graph))
        except nx.NetworkXUnfeasible:
            # Handle cycles by breaking weakest edges
            ordered_ids = self._break_cycles_and_sort(module_graph)

        # Return modules in order
        id_to_module = {m.id: m for m in self.learning_modules}
        return [id_to_module[mid] for mid in ordered_ids]

    def _estimate_duration(self, concepts: Set[str]) -> float:
        """Estimate learning time in hours."""
        # Base: 15 min per concept
        base_time = len(concepts) * 0.25

        # Add time for complex concepts (high in-degree)
        complexity_factor = sum(
            0.1 * self.graph.in_degree(c) for c in concepts
        )

        return base_time + complexity_factor

    def _calculate_difficulty(self, concepts: Set[str]) -> int:
        """Calculate average difficulty level (1-5)."""
        if not concepts:
            return 1

        # Use graph depth as difficulty proxy
        depths = []
        for concept in concepts:
            # Count maximum path length from roots
            depth = 0
            for root in [n for n in self.graph.nodes()
                        if self.graph.in_degree(n) == 0]:
                try:
                    path_len = nx.shortest_path_length(
                        self.graph, root, concept
                    )
                    depth = max(depth, path_len)
                except nx.NetworkXNoPath:
                    continue
            depths.append(depth)

        avg_depth = sum(depths) / len(depths) if depths else 0

        # Map to 1-5 scale
        return min(5, max(1, int(avg_depth / 2) + 1))

    def _generate_module_name(self, concepts: Set[str]) -> str:
        """Generate descriptive module name from concepts."""
        # Use most central concept as basis
        subgraph = self.graph.subgraph(concepts)
        centrality = nx.degree_centrality(subgraph)

        if centrality:
            central = max(centrality, key=centrality.get)
            return f"{central} and Related Concepts"
        return "Learning Module"

    def _generate_objectives(self, concepts: Set[str]) -> List[str]:
        """Generate learning objectives for module."""
        objectives = []
        for concept in list(concepts)[:5]:  # Limit to 5
            objectives.append(f"Understand and apply {concept}")
        return objectives
```

## Pedagogical Coherence Metrics

### Difficulty Progression Validation

```python
from scipy.stats import spearmanr
from typing import Tuple

def validate_difficulty_progression(
    curriculum: List[LearningModule]
) -> Tuple[float, str]:
    """
    Validate that curriculum follows proper difficulty progression.
    Returns Spearman correlation and interpretation.

    Expected: Positive correlation (difficulty increases over time)
    """
    if len(curriculum) < 3:
        return 1.0, "Too few modules to validate"

    positions = list(range(len(curriculum)))
    difficulties = [m.difficulty_level for m in curriculum]

    correlation, p_value = spearmanr(positions, difficulties)

    if correlation > 0.7:
        interpretation = "Excellent progression"
    elif correlation > 0.5:
        interpretation = "Good progression"
    elif correlation > 0.3:
        interpretation = "Acceptable progression"
    elif correlation > 0:
        interpretation = "Weak progression - consider reordering"
    else:
        interpretation = "Poor progression - needs restructuring"

    return correlation, interpretation


def validate_bloom_progression(
    curriculum: List[LearningModule],
    concept_bloom_levels: Dict[str, int]
) -> float:
    """
    Validate Bloom's Taxonomy progression.
    Lower-order thinking → Higher-order thinking.
    """
    positions = []
    bloom_levels = []

    pos = 0
    for module in curriculum:
        for concept in module.concepts:
            if concept in concept_bloom_levels:
                positions.append(pos)
                bloom_levels.append(concept_bloom_levels[concept])
                pos += 1

    if len(positions) < 3:
        return 1.0

    correlation, _ = spearmanr(positions, bloom_levels)
    return correlation
```

### Prerequisite Coverage Validation

```python
def validate_prerequisite_coverage(
    curriculum: List[LearningModule],
    concept_graph: nx.DiGraph
) -> Dict[str, List[str]]:
    """
    Ensure all prerequisites are covered before dependent concepts.
    Returns dict of violations: {concept: [missing_prereqs]}.
    """
    violations = {}
    learned = set()

    for module in curriculum:
        for concept in module.concepts:
            # Check all prerequisites
            prereqs = set(concept_graph.predecessors(concept))
            missing = prereqs - learned

            if missing:
                violations[concept] = list(missing)

            learned.add(concept)

    return violations


def calculate_coverage_score(violations: Dict[str, List[str]]) -> float:
    """Calculate percentage of concepts with all prerequisites covered."""
    if not violations:
        return 1.0

    # This requires knowing total concept count
    # Simplified: 1 - (violation_ratio)
    total_violations = sum(len(v) for v in violations.values())
    return max(0, 1 - (total_violations * 0.1))
```

### Module Coherence Metrics

```python
def calculate_module_coherence(
    module: LearningModule,
    concept_embeddings: Dict[str, np.ndarray]
) -> float:
    """
    Calculate semantic coherence of concepts within a module.
    Higher = more cohesive topic grouping.
    """
    if len(module.concepts) < 2:
        return 1.0

    embeddings = [concept_embeddings[c] for c in module.concepts
                  if c in concept_embeddings]

    if len(embeddings) < 2:
        return 1.0

    # Calculate average pairwise similarity
    similarities = []
    for i, emb1 in enumerate(embeddings):
        for emb2 in embeddings[i+1:]:
            sim = np.dot(emb1, emb2) / (np.linalg.norm(emb1) * np.linalg.norm(emb2))
            similarities.append(sim)

    return float(np.mean(similarities))


def calculate_curriculum_coherence(
    curriculum: List[LearningModule],
    concept_embeddings: Dict[str, np.ndarray]
) -> Dict[str, float]:
    """Calculate coherence metrics for entire curriculum."""
    module_scores = [
        calculate_module_coherence(m, concept_embeddings)
        for m in curriculum
    ]

    return {
        "average_module_coherence": np.mean(module_scores),
        "min_module_coherence": np.min(module_scores),
        "coherence_variance": np.var(module_scores),
    }
```

## Complete Curriculum Generation Pipeline

```python
class CurriculumGenerator:
    """Complete pipeline for curriculum generation."""

    def __init__(
        self,
        concept_graph: nx.DiGraph,
        concept_embeddings: Dict[str, np.ndarray],
        bloom_levels: Dict[str, int]
    ):
        self.graph = concept_graph
        self.embeddings = concept_embeddings
        self.bloom_levels = bloom_levels

    async def generate(self) -> Dict:
        """
        Generate complete curriculum structure.

        Returns:
            {
                "modules": List[LearningModule],
                "metrics": Dict[str, float],
                "validation": Dict[str, Any]
            }
        """
        # Step 1: Detect topic modules
        modules = detect_modules_leiden(self.graph)

        # Step 2: Build curriculum structure
        builder = CurriculumBuilder(self.graph, modules)
        curriculum = builder.build_curriculum()

        # Step 3: Calculate importance for ordering
        pagerank = concept_pagerank(self.graph)

        # Step 4: Refine ordering within modules
        for module in curriculum:
            module.concepts = prioritize_by_importance(
                module.concepts, pagerank
            )

        # Step 5: Validate and compute metrics
        validation = {
            "difficulty_progression": validate_difficulty_progression(curriculum),
            "bloom_progression": validate_bloom_progression(
                curriculum, self.bloom_levels
            ),
            "prerequisite_violations": validate_prerequisite_coverage(
                curriculum, self.graph
            ),
        }

        metrics = calculate_curriculum_coherence(curriculum, self.embeddings)

        return {
            "modules": curriculum,
            "metrics": metrics,
            "validation": validation,
        }
```

## Output Formats

### Curriculum JSON Schema

```python
CURRICULUM_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string"},
        "description": {"type": "string"},
        "total_duration_hours": {"type": "number"},
        "modules": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "order": {"type": "integer"},
                    "prerequisites": {
                        "type": "array",
                        "items": {"type": "string"}
                    },
                    "concepts": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "name": {"type": "string"},
                                "bloom_level": {"type": "integer"},
                                "difficulty": {"type": "integer"},
                                "duration_minutes": {"type": "integer"}
                            }
                        }
                    },
                    "learning_objectives": {
                        "type": "array",
                        "items": {"type": "string"}
                    },
                    "estimated_duration_hours": {"type": "number"},
                    "difficulty_level": {"type": "integer"}
                }
            }
        },
        "metrics": {
            "type": "object",
            "properties": {
                "coherence_score": {"type": "number"},
                "difficulty_progression": {"type": "number"},
                "bloom_progression": {"type": "number"}
            }
        }
    }
}
```

### Export Functions

```python
import json

def export_curriculum_json(
    curriculum: List[LearningModule],
    metrics: Dict[str, float],
    output_path: str
):
    """Export curriculum to JSON format."""
    data = {
        "title": "Generated Learning Curriculum",
        "total_duration_hours": sum(m.estimated_duration for m in curriculum),
        "modules": [
            {
                "id": m.id,
                "name": m.name,
                "order": i + 1,
                "prerequisites": m.prerequisites,
                "concepts": m.concepts,
                "learning_objectives": m.learning_objectives,
                "estimated_duration_hours": m.estimated_duration,
                "difficulty_level": m.difficulty_level,
            }
            for i, m in enumerate(curriculum)
        ],
        "metrics": metrics,
    }

    with open(output_path, 'w') as f:
        json.dump(data, f, indent=2)


def export_curriculum_markdown(
    curriculum: List[LearningModule],
    output_path: str
):
    """Export curriculum to human-readable Markdown."""
    lines = ["# Learning Curriculum\n"]

    for i, module in enumerate(curriculum, 1):
        lines.append(f"## Module {i}: {module.name}\n")
        lines.append(f"**Duration**: {module.estimated_duration:.1f} hours")
        lines.append(f"**Difficulty**: {'⭐' * module.difficulty_level}\n")

        if module.prerequisites:
            lines.append(f"**Prerequisites**: {', '.join(module.prerequisites)}\n")

        lines.append("### Learning Objectives")
        for obj in module.learning_objectives:
            lines.append(f"- {obj}")

        lines.append("\n### Concepts")
        for concept in module.concepts:
            lines.append(f"1. {concept}")

        lines.append("\n---\n")

    with open(output_path, 'w') as f:
        f.write('\n'.join(lines))
```

## Best Practices

### 1. Module Size Guidelines

```python
MODULE_SIZE_GUIDELINES = {
    "min_concepts": 3,      # Minimum for coherent topic
    "max_concepts": 15,     # Maximum before splitting
    "optimal_range": (5, 10),  # Sweet spot
    "max_duration_hours": 4,   # Single session limit
}
```

### 2. Difficulty Balancing

```python
def balance_difficulty(curriculum: List[LearningModule]) -> List[LearningModule]:
    """
    Balance difficulty progression to avoid steep jumps.
    Maximum difficulty increase between adjacent modules: 1 level.
    """
    balanced = [curriculum[0]]

    for i in range(1, len(curriculum)):
        current = curriculum[i]
        previous = balanced[-1]

        diff_jump = current.difficulty_level - previous.difficulty_level

        if diff_jump > 1:
            # Insert bridge module or adjust difficulty
            current.difficulty_level = previous.difficulty_level + 1

        balanced.append(current)

    return balanced
```

### 3. Learning Path Alternatives

```python
def generate_alternative_paths(
    curriculum: List[LearningModule],
    learner_profile: str
) -> List[LearningModule]:
    """
    Generate alternative learning paths based on learner profile.

    Profiles:
    - "fast": Skip foundational modules if prerequisites met
    - "thorough": Include all optional content
    - "focused": Only core concepts, skip advanced
    """
    if learner_profile == "fast":
        return [m for m in curriculum if m.difficulty_level >= 2]
    elif learner_profile == "focused":
        return [m for m in curriculum if m.difficulty_level <= 3]
    else:
        return curriculum
```

## References

1. Kahn, A. B. (1962). "Topological sorting of large networks." Communications of the ACM.
2. Blondel, V. D., et al. (2008). "Fast unfolding of communities in large networks." Journal of Statistical Mechanics.
3. Traag, V. A., et al. (2019). "From Louvain to Leiden: guaranteeing well-connected communities." Scientific Reports.
4. Page, L., et al. (1999). "The PageRank citation ranking: Bringing order to the web." Stanford InfoLab.
5. Anderson, L. W., & Krathwohl, D. R. (2001). "A taxonomy for learning, teaching, and assessing."
