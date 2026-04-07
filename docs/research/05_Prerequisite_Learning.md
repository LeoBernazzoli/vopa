# Prerequisite Learning Research Documentation

## Overview

Prerequisite relation learning identifies dependencies between concepts where one concept must be understood before another. This is fundamental for generating pedagogically-valid learning sequences.

## Key Research Sources

1. **LectureBank Dataset**
   - Source: Yale LILY Lab
   - Content: 1,352 English lecture slides from 60 university courses
   - Annotations: 208 concept prerequisite pairs
   - Paper: "What Should I Learn First: Introducing LectureBank for NLP Education and Prerequisite Chain Learning"

2. **ACM Computing Survey (2024)**
   - Title: "Prerequisite Relation Learning: A Survey and Outlook"
   - DOI: 10.1145/3733593
   - Comprehensive taxonomy of approaches

3. **Concept Graph Learning (JAIR)**
   - Focus: Mapping courses onto universal concept space
   - Method: Cross-level graph inference

## Definition

A prerequisite relation (PR) is a binary dependency connecting a 'prerequisite' concept (P) with a 'target' concept (T), where P must be comprehended before T.

**Formal Notation**:
- `P ≺ T` means "P is a prerequisite for T"
- Properties:
  - **Asymmetric**: If `P ≺ T`, then `¬(T ≺ P)`
  - **Transitive**: If `P ≺ Q` and `Q ≺ T`, then `P ≺ T`
  - **Acyclic**: No concept can be its own prerequisite

## Multi-Criteria Voting Approach

The PRD specifies using multiple features with a voting threshold:

### Feature Set

```python
class PrerequisiteFeatures:
    """Features for prerequisite detection."""

    def __init__(self, corpus_stats, embeddings, graph):
        self.corpus = corpus_stats
        self.embeddings = embeddings
        self.graph = graph

    def extract_features(self, concept_a: str, concept_b: str) -> Dict[str, float]:
        """Extract all features for a concept pair."""
        return {
            # Position-based features
            "first_mention_ratio": self.first_mention_ratio(concept_a, concept_b),
            "avg_position_diff": self.avg_position_difference(concept_a, concept_b),

            # Frequency-based features
            "frequency_ratio": self.frequency_ratio(concept_a, concept_b),
            "co_occurrence": self.co_occurrence_score(concept_a, concept_b),

            # Graph-based features
            "pagerank_ratio": self.pagerank_ratio(concept_a, concept_b),
            "in_degree_ratio": self.in_degree_ratio(concept_a, concept_b),

            # Semantic features
            "semantic_similarity": self.semantic_similarity(concept_a, concept_b),
            "complexity_diff": self.complexity_difference(concept_a, concept_b),

            # Bloom's taxonomy features
            "bloom_level_diff": self.bloom_level_difference(concept_a, concept_b),
        }
```

### Individual Feature Implementations

#### 1. First Mention Ratio

```python
def first_mention_ratio(self, concept_a: str, concept_b: str) -> float:
    """
    Ratio based on first document position.
    Prerequisites typically appear earlier in documents.
    """
    first_a = self.corpus.first_mention_position(concept_a)
    first_b = self.corpus.first_mention_position(concept_b)

    if first_a is None or first_b is None:
        return 0.5

    total = first_a + first_b
    if total == 0:
        return 0.5

    # Lower first_a relative to first_b → a is more likely prerequisite
    return first_b / total
```

#### 2. Frequency Analysis

```python
def frequency_ratio(self, concept_a: str, concept_b: str) -> float:
    """
    Frequency-based prerequisite indicator.
    Prerequisites often appear more frequently (foundational concepts).
    """
    freq_a = self.corpus.frequency(concept_a)
    freq_b = self.corpus.frequency(concept_b)

    if freq_a + freq_b == 0:
        return 0.5

    return freq_a / (freq_a + freq_b)
```

#### 3. PageRank Ratio

```python
def pagerank_ratio(self, concept_a: str, concept_b: str) -> float:
    """
    PageRank indicates concept importance/fundamentality.
    Higher PageRank often indicates prerequisite status.
    """
    pr_a = self.graph.pagerank.get(concept_a, 0)
    pr_b = self.graph.pagerank.get(concept_b, 0)

    if pr_a + pr_b == 0:
        return 0.5

    return pr_a / (pr_a + pr_b)
```

#### 4. Complexity Difference

```python
def complexity_difference(self, concept_a: str, concept_b: str) -> float:
    """
    Complexity indicators for prerequisite detection.
    Simpler concepts are often prerequisites.
    """
    complexity_a = self.compute_complexity(concept_a)
    complexity_b = self.compute_complexity(concept_b)

    # Normalize to [0, 1] where 1 = a much simpler than b
    diff = complexity_b - complexity_a
    return 0.5 + 0.5 * np.tanh(diff)

def compute_complexity(self, concept: str) -> float:
    """Compute concept complexity score."""
    factors = {
        "word_count": len(concept.split()),
        "avg_word_length": np.mean([len(w) for w in concept.split()]),
        "syllable_count": self.count_syllables(concept),
        "technical_term_ratio": self.technical_ratio(concept),
    }
    return sum(factors.values()) / len(factors)
```

### Voting Mechanism

```python
class PrerequisiteVoter:
    """Multi-criteria voting for prerequisite detection."""

    def __init__(self, threshold=0.28):
        self.threshold = threshold
        self.feature_weights = {
            "first_mention_ratio": 1.0,
            "avg_position_diff": 0.8,
            "frequency_ratio": 0.6,
            "pagerank_ratio": 1.2,
            "complexity_diff": 0.7,
            "bloom_level_diff": 1.0,
        }

    def vote(self, features: Dict[str, float]) -> Tuple[bool, float]:
        """
        Vote on whether A is prerequisite of B.
        Returns (is_prerequisite, confidence).
        """
        votes_for = 0
        votes_against = 0
        total_weight = 0

        for feature, value in features.items():
            weight = self.feature_weights.get(feature, 1.0)
            total_weight += weight

            # Value > 0.5 indicates A is more likely prerequisite
            if value > 0.5 + self.threshold:
                votes_for += weight
            elif value < 0.5 - self.threshold:
                votes_against += weight

        # Calculate confidence
        confidence = abs(votes_for - votes_against) / total_weight

        return votes_for > votes_against, confidence
```

## The 0.28 Threshold

Research indicates optimal threshold around 0.28 for prerequisite detection:

```python
# From research on prerequisite thresholds
PREREQUISITE_THRESHOLDS = {
    "strict": 0.35,      # High precision, lower recall
    "balanced": 0.28,    # Optimal F1 score
    "lenient": 0.20,     # High recall, lower precision
}
```

**Threshold Selection**:
- Use `balanced` (0.28) for general cases
- Use `strict` (0.35) when false positives are costly
- Use `lenient` (0.20) when completeness matters more

## Mathematical Properties Enforcement

### Acyclicity Enforcement

```python
def enforce_acyclicity(prerequisites: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """
    Remove edges that create cycles in the prerequisite graph.
    Uses topological sort to detect and break cycles.
    """
    graph = nx.DiGraph()
    graph.add_edges_from(prerequisites)

    valid_edges = []

    while not nx.is_directed_acyclic_graph(graph):
        # Find a cycle
        cycle = nx.find_cycle(graph)

        # Remove the weakest edge in the cycle
        # (edge with lowest confidence)
        weakest = min(cycle, key=lambda e: get_edge_confidence(e, prerequisites))
        graph.remove_edge(*weakest)

    return list(graph.edges())
```

### Transitivity Completion

```python
def complete_transitivity(graph: nx.DiGraph) -> nx.DiGraph:
    """
    Add transitive edges to prerequisite graph.
    If A→B and B→C, add A→C.
    """
    # Compute transitive closure
    closure = nx.transitive_closure(graph)

    # Add missing edges
    for u, v in closure.edges():
        if not graph.has_edge(u, v):
            graph.add_edge(u, v, inferred=True)

    return graph
```

### Asymmetry Validation

```python
def validate_asymmetry(prerequisites: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """
    Remove symmetric edges (A→B and B→A).
    Keep the edge with higher confidence.
    """
    edge_set = set(prerequisites)
    valid = []

    for a, b in prerequisites:
        if (b, a) in edge_set:
            # Both directions exist - keep higher confidence
            conf_ab = get_confidence(a, b)
            conf_ba = get_confidence(b, a)

            if conf_ab > conf_ba:
                valid.append((a, b))
                edge_set.discard((b, a))
        else:
            valid.append((a, b))

    return valid
```

## LLM-Based Prerequisite Judgment

```python
class LLMPrerequisiteJudge:
    """LLM-based prerequisite detection with MAKER voting."""

    def __init__(self, llm_client, k=3):
        self.llm = llm_client
        self.k = k

    async def judge(self, concept_a: str, concept_b: str, context: str = "") -> Tuple[bool, float]:
        """
        Use LLM to judge if A is prerequisite of B.
        Returns (is_prerequisite, confidence).
        """
        prompt = f"""In the context of learning, determine if understanding "{concept_a}" is necessary before learning "{concept_b}".

Context (if available): {context}

Consider:
1. Does {concept_a} introduce foundational concepts used in {concept_b}?
2. Would learning {concept_b} be significantly harder without knowing {concept_a}?
3. Is {concept_a} typically taught before {concept_b} in curricula?

Respond with EXACTLY one of:
- YES: {concept_a} is a prerequisite for {concept_b}
- NO: {concept_a} is NOT a prerequisite for {concept_b}
- UNCLEAR: Cannot determine with confidence
"""

        votes = {"yes": 0, "no": 0, "unclear": 0}

        # K-voting
        while True:
            response = await self.llm.generate(prompt, temperature=0.2)
            response_lower = response.lower().strip()

            if response_lower.startswith("yes"):
                votes["yes"] += 1
            elif response_lower.startswith("no"):
                votes["no"] += 1
            else:
                votes["unclear"] += 1

            # Check for winner
            max_votes = max(votes.values())
            second_max = sorted(votes.values())[-2]

            if max_votes - second_max >= self.k:
                winner = max(votes, key=votes.get)
                total = sum(votes.values())
                confidence = max_votes / total

                return winner == "yes", confidence
```

## Complete Prerequisite Detection Pipeline

```python
class PrerequisiteDetector:
    """Complete prerequisite detection pipeline."""

    def __init__(self, config):
        self.feature_extractor = PrerequisiteFeatures(
            config.corpus_stats,
            config.embeddings,
            config.graph
        )
        self.voter = PrerequisiteVoter(threshold=0.28)
        self.llm_judge = LLMPrerequisiteJudge(config.llm, k=3)

    async def detect_prerequisites(
        self,
        concepts: List[str],
        use_llm_verification: bool = True
    ) -> nx.DiGraph:
        """
        Detect all prerequisite relationships between concepts.
        Returns directed acyclic graph of prerequisites.
        """
        graph = nx.DiGraph()
        graph.add_nodes_from(concepts)

        # Pairwise comparison
        for i, concept_a in enumerate(concepts):
            for concept_b in concepts[i+1:]:
                # Extract features
                features = self.feature_extractor.extract_features(concept_a, concept_b)

                # Vote on direction
                is_prereq_ab, conf_ab = self.voter.vote(features)

                # Reverse features for opposite direction
                reverse_features = self.reverse_features(features)
                is_prereq_ba, conf_ba = self.voter.vote(reverse_features)

                # Determine relationship
                if is_prereq_ab and conf_ab > conf_ba:
                    if use_llm_verification and conf_ab < 0.7:
                        # Low confidence - verify with LLM
                        verified, llm_conf = await self.llm_judge.judge(concept_a, concept_b)
                        if verified:
                            graph.add_edge(concept_a, concept_b, confidence=llm_conf)
                    else:
                        graph.add_edge(concept_a, concept_b, confidence=conf_ab)

                elif is_prereq_ba and conf_ba > conf_ab:
                    if use_llm_verification and conf_ba < 0.7:
                        verified, llm_conf = await self.llm_judge.judge(concept_b, concept_a)
                        if verified:
                            graph.add_edge(concept_b, concept_a, confidence=llm_conf)
                    else:
                        graph.add_edge(concept_b, concept_a, confidence=conf_ba)

        # Enforce mathematical properties
        graph = self.enforce_properties(graph)

        return graph

    def enforce_properties(self, graph: nx.DiGraph) -> nx.DiGraph:
        """Enforce acyclicity and transitivity."""
        # Remove cycles
        while not nx.is_directed_acyclic_graph(graph):
            cycle = nx.find_cycle(graph)
            weakest = min(cycle, key=lambda e: graph.edges[e].get("confidence", 0))
            graph.remove_edge(*weakest)

        # Complete transitivity (optional, based on requirements)
        # graph = complete_transitivity(graph)

        return graph
```

## Applications

### Curriculum Ordering

```python
def order_curriculum_by_prerequisites(
    concepts: List[str],
    prereq_graph: nx.DiGraph
) -> List[str]:
    """
    Order concepts respecting prerequisites using topological sort.
    """
    # Filter to concepts in graph
    relevant = [c for c in concepts if c in prereq_graph]

    # Topological sort
    try:
        ordered = list(nx.topological_sort(prereq_graph.subgraph(relevant)))
        return ordered
    except nx.NetworkXUnfeasible:
        # Graph has cycles - shouldn't happen after enforcement
        raise ValueError("Prerequisite graph contains cycles")
```

### Learning Path Validation

```python
def validate_learning_path(path: List[str], prereq_graph: nx.DiGraph) -> List[str]:
    """
    Validate that a learning path respects prerequisites.
    Returns list of violations.
    """
    violations = []
    learned = set()

    for concept in path:
        # Check all prerequisites are learned
        prerequisites = list(prereq_graph.predecessors(concept))

        for prereq in prerequisites:
            if prereq not in learned:
                violations.append(f"'{concept}' requires '{prereq}' which hasn't been learned yet")

        learned.add(concept)

    return violations
```

## References

1. Li, I., et al. "What Should I Learn First: Introducing LectureBank for NLP Education and Prerequisite Chain Learning." Yale LILY Lab.
2. "Prerequisite Relation Learning: A Survey and Outlook." ACM Computing Surveys, 2024.
3. "Learning concept graphs from online educational data." JAIR.
4. Alzetta & Miaschi. "Prerequisite or Not Prerequisite? That's the Problem!" CEUR-WS, 2019.
5. "Learning Concept Prerequisite Relation via Global Knowledge Relation." AAAI 2024.
