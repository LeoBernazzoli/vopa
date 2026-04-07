# KGGen and GraphRAG Research Documentation

## Overview

This document covers two complementary approaches to knowledge graph construction and retrieval:
1. **KGGen**: Text-to-knowledge-graph generation for building KGs from documents
2. **GraphRAG**: Microsoft's approach to using knowledge graphs for enhanced retrieval

## KGGen: Text-to-Knowledge-Graph Generation

### Source Information

- **Paper**: "KGGen: Extracting Knowledge Graphs from Plain Text with Language Models"
- **Authors**: Stanford STAIR Lab (Belinda Mo, Kyssen Yu, Joshua Kazdan, et al.)
- **arXiv**: [2502.09956](https://arxiv.org/abs/2502.09956)
- **Conference**: NeurIPS 2025
- **GitHub**: [github.com/stair-lab/kg-gen](https://github.com/stair-lab/kg-gen)

### Key Features

1. **Entity Clustering**: Unlike other extractors, KGGen clusters related entities to reduce sparsity
2. **Multiple Provider Support**: OpenAI, Anthropic, Ollama, Gemini, Deepseek via LiteLLM
3. **Structured Output**: Uses DSPy for reliable structured generation
4. **MINE Benchmark**: First benchmark for evaluating KG extraction quality

### Installation and Usage

```python
# Installation
pip install kg-gen

# Basic usage
from kg_gen import KGGen

# Initialize with preferred model
kg = KGGen(model="claude-3-sonnet")

# Extract knowledge graph from text
text = """
Machine learning is a subset of artificial intelligence.
Deep learning is a type of machine learning that uses neural networks.
Transformers are a deep learning architecture used in NLP.
"""

graph = kg.extract(text)

# Access entities and relationships
for entity in graph.entities:
    print(f"Entity: {entity.name}, Type: {entity.type}")

for relation in graph.relations:
    print(f"{relation.source} --[{relation.type}]--> {relation.target}")
```

### Comparison with Other Extractors

| Feature | KGGen | GraphRAG | LangChain | LlamaIndex |
|---------|-------|----------|-----------|------------|
| Entity Clustering | Yes | No | No | No |
| Reduces Sparsity | Yes | Partial | No | No |
| Hierarchy Detection | Yes | Via Communities | Limited | Limited |
| Benchmark (MINE) | 0.85+ | ~0.70 | ~0.65 | ~0.68 |

### Application to PCVM

```python
class PCVMKnowledgeGraphBuilder:
    """Build concept graphs using KGGen approach."""

    def __init__(self, llm_client):
        self.kg_gen = KGGen(model="claude-3-sonnet")
        self.llm = llm_client

    async def build_concept_graph(self, chunks: List[str]) -> ConceptGraph:
        """
        Build concept graph from document chunks.
        Focuses on concepts rather than named entities.
        """
        # Extract raw graph from each chunk
        raw_graphs = []
        for chunk in chunks:
            graph = self.kg_gen.extract(
                chunk,
                entity_types=["CONCEPT", "SKILL", "PRINCIPLE", "METHODOLOGY"],
                relation_types=["REQUIRES", "PART_OF", "RELATED_TO", "ENABLES"]
            )
            raw_graphs.append(graph)

        # Merge graphs with clustering
        merged = self.merge_and_cluster(raw_graphs)

        return merged

    def merge_and_cluster(self, graphs: List[Graph]) -> ConceptGraph:
        """Merge graphs and cluster similar entities."""
        all_entities = []
        all_relations = []

        for g in graphs:
            all_entities.extend(g.entities)
            all_relations.extend(g.relations)

        # Cluster similar entities
        clustered = self.cluster_entities(all_entities)

        # Remap relations to clustered entities
        remapped = self.remap_relations(all_relations, clustered)

        return ConceptGraph(entities=clustered, relations=remapped)
```

## Microsoft GraphRAG

### Source Information

- **Paper**: "From Local to Global: A Graph RAG Approach to Query-Focused Summarization"
- **arXiv**: [2404.16130](https://arxiv.org/abs/2404.16130)
- **GitHub**: [github.com/microsoft/graphrag](https://github.com/microsoft/graphrag)
- **Documentation**: [microsoft.github.io/graphrag](https://microsoft.github.io/graphrag)

### Architecture Overview

```
Documents → [Chunking] → [Entity Extraction] → [Graph Construction]
                                                      ↓
                                            [Community Detection]
                                                      ↓
                                            [Hierarchical Summarization]
                                                      ↓
                                            [Query Processing (Map-Reduce)]
```

### Key Components

#### 1. Entity and Relationship Extraction

```python
# GraphRAG extracts:
# - Entities: Named entities, concepts, objects
# - Relationships: Connections between entities
# - Claims: Key assertions about entities

class GraphRAGExtractor:
    def extract(self, text_units: List[str]) -> KnowledgeGraph:
        entities = []
        relationships = []
        claims = []

        for unit in text_units:
            # LLM extraction
            result = self.llm.extract_elements(
                unit,
                entity_types=["PERSON", "ORGANIZATION", "CONCEPT", "EVENT"],
                relationship_types=["RELATED_TO", "PART_OF", "CAUSED_BY"]
            )
            entities.extend(result.entities)
            relationships.extend(result.relationships)
            claims.extend(result.claims)

        return KnowledgeGraph(entities, relationships, claims)
```

#### 2. Hierarchical Community Detection (Leiden Algorithm)

```python
import networkx as nx
from cdlib import algorithms

def detect_hierarchical_communities(graph: nx.Graph) -> Dict[int, List[Set]]:
    """
    Detect communities at multiple levels using Leiden algorithm.
    Returns dict mapping level to list of communities at that level.
    """
    hierarchy = {}

    # Level 0: Full graph communities
    communities_0 = algorithms.leiden(graph)
    hierarchy[0] = [set(c) for c in communities_0.communities]

    # Recursively detect sub-communities
    for level in range(1, 5):  # Max 5 levels
        hierarchy[level] = []

        for community in hierarchy[level - 1]:
            if len(community) > 10:  # Only subdivide large communities
                subgraph = graph.subgraph(community)
                sub_communities = algorithms.leiden(subgraph)

                for sub_c in sub_communities.communities:
                    if len(sub_c) >= 3:  # Minimum community size
                        hierarchy[level].append(set(sub_c))

        if not hierarchy[level]:
            break

    return hierarchy
```

#### 3. Community Summarization

```python
class CommunitySummarizer:
    """Generate hierarchical summaries for communities."""

    def __init__(self, llm_client):
        self.llm = llm_client

    async def summarize_hierarchy(
        self,
        graph: nx.Graph,
        communities: Dict[int, List[Set]]
    ) -> Dict[str, str]:
        """
        Generate summaries bottom-up through hierarchy.
        Lower level summaries feed into higher level ones.
        """
        summaries = {}

        # Start from lowest level (most specific)
        max_level = max(communities.keys())

        for level in range(max_level, -1, -1):
            for i, community in enumerate(communities[level]):
                community_id = f"L{level}_C{i}"

                # Get entities in this community
                entities = [graph.nodes[n] for n in community]

                # Get child summaries if any
                child_summaries = self.get_child_summaries(
                    community, communities, summaries, level
                )

                # Generate summary
                summary = await self.llm.summarize_community(
                    entities=entities,
                    child_summaries=child_summaries,
                    level=level
                )

                summaries[community_id] = summary

        return summaries
```

#### 4. Query Processing (Map-Reduce)

```python
class GraphRAGQueryProcessor:
    """Process queries using map-reduce over community summaries."""

    async def answer_global_query(
        self,
        query: str,
        summaries: Dict[str, str],
        level: int = 0
    ) -> str:
        """
        Answer a global query using community summaries.
        """
        # Map phase: Get partial answers from each community
        partial_answers = []

        for community_id, summary in summaries.items():
            if community_id.startswith(f"L{level}_"):
                partial = await self.llm.answer_from_summary(
                    query=query,
                    summary=summary
                )
                if partial.is_relevant:
                    partial_answers.append(partial.answer)

        # Reduce phase: Combine partial answers
        final_answer = await self.llm.combine_answers(
            query=query,
            partial_answers=partial_answers
        )

        return final_answer
```

### Search Modes

| Mode | Description | Use Case |
|------|-------------|----------|
| Global | Uses community summaries | Holistic questions about corpus |
| Local | Fans out from specific entities | Questions about specific concepts |
| DRIFT | Entity + community context | Balanced queries |
| Basic | Standard RAG | Simple lookups |

### Performance Results

From the paper:
- **Comprehensiveness**: GraphRAG 70-80% win rate vs naive RAG
- **Diversity**: GraphRAG significantly better
- **Token Efficiency**: 20-70% reduction per query at intermediate levels

## Combining KGGen and GraphRAG for PCVM

### Concept-Focused Knowledge Graph

Unlike entity-focused GraphRAG, PCVM needs **concept graphs**:

```python
class PCVMConceptGraphRAG:
    """
    Adapted GraphRAG for pedagogical concepts rather than entities.
    """

    def __init__(self, config):
        self.concept_extractor = ConceptExtractor(config.llm)
        self.community_detector = CommunityDetector()
        self.summarizer = PedagogicalSummarizer(config.llm)

    async def build_pedagogical_graph(self, documents: List[str]) -> PedagogicalGraph:
        """
        Build concept graph with pedagogical metadata.
        """
        # 1. Extract concepts (not entities)
        concepts = await self.concept_extractor.extract_all(documents)

        # 2. Build concept relationship graph
        graph = self.build_relationship_graph(concepts)

        # 3. Detect topic communities (potential modules)
        communities = self.community_detector.detect(graph)

        # 4. Generate pedagogical summaries
        summaries = await self.summarizer.summarize(graph, communities)

        return PedagogicalGraph(
            concepts=concepts,
            graph=graph,
            communities=communities,
            summaries=summaries
        )
```

### Similarity Thresholds (from PRD)

```python
# Embedding similarity thresholds for merging
SIMILARITY_THRESHOLDS = {
    "high_confidence_merge": 0.85,    # Auto-merge without verification
    "medium_confidence": (0.70, 0.85), # Requires additional verification
    "low_confidence": 0.70,            # Below this, don't merge
}

def should_merge_concepts(sim_score: float) -> str:
    """Determine merge action based on similarity."""
    if sim_score >= SIMILARITY_THRESHOLDS["high_confidence_merge"]:
        return "AUTO_MERGE"
    elif sim_score >= SIMILARITY_THRESHOLDS["medium_confidence"][0]:
        return "VERIFY_THEN_MERGE"
    else:
        return "DO_NOT_MERGE"
```

## FAISS Integration

### Building Efficient Indices

```python
import faiss
import numpy as np

class ConceptIndex:
    """FAISS-based concept similarity index."""

    def __init__(self, embedding_model, dimension=768):
        self.model = embedding_model
        self.dimension = dimension
        self.index = None
        self.concepts = []

    def build(self, concepts: List[str]):
        """Build FAISS index from concepts."""
        self.concepts = concepts

        # Generate embeddings
        embeddings = self.model.encode(concepts)
        embeddings = embeddings.astype('float32')

        # Normalize for cosine similarity
        faiss.normalize_L2(embeddings)

        # Create index
        self.index = faiss.IndexFlatIP(self.dimension)
        self.index.add(embeddings)

    def search(self, query: str, k: int = 10, threshold: float = 0.70) -> List[Tuple[str, float]]:
        """Search for similar concepts."""
        query_emb = self.model.encode([query]).astype('float32')
        faiss.normalize_L2(query_emb)

        scores, indices = self.index.search(query_emb, k)

        results = []
        for score, idx in zip(scores[0], indices[0]):
            if score >= threshold:
                results.append((self.concepts[idx], float(score)))

        return results

    def find_duplicates(self, threshold: float = 0.85) -> List[Tuple[str, str, float]]:
        """Find all duplicate pairs above threshold."""
        duplicates = []

        for i, concept in enumerate(self.concepts):
            query_emb = self.model.encode([concept]).astype('float32')
            faiss.normalize_L2(query_emb)

            scores, indices = self.index.search(query_emb, k=10)

            for score, idx in zip(scores[0], indices[0]):
                if idx > i and score >= threshold:  # Avoid duplicates
                    duplicates.append((concept, self.concepts[idx], float(score)))

        return duplicates
```

## Best Practices

### 1. Concept vs Entity Extraction

- **Entities**: Named things (people, places, organizations)
- **Concepts**: Abstract ideas, skills, principles, methodologies
- For PCVM, focus on **concepts** with educational value

### 2. Relationship Types

```python
PCVM_RELATIONSHIP_TYPES = [
    "PREREQUISITE_OF",    # A must be learned before B
    "PART_OF",            # A is a component of B
    "RELATED_TO",         # A and B are related
    "EXAMPLE_OF",         # A is an example of B
    "CONTRASTS_WITH",     # A is different from B
    "ENABLES",            # Understanding A enables learning B
    "SPECIALIZATION_OF",  # A is a more specific form of B
]
```

### 3. Community Detection Parameters

```python
COMMUNITY_DETECTION_CONFIG = {
    "algorithm": "leiden",  # Better than Louvain for hierarchies
    "resolution": 1.0,      # Standard modularity
    "min_community_size": 3,
    "max_levels": 5,
    "quality_function": "modularity",
}
```

### 4. Summarization Guidelines

- Keep summaries concise (100-300 words)
- Focus on key concepts and relationships
- Include learning objectives where relevant
- Maintain pedagogical relevance

## References

1. Mo, B., et al. (2025). "KGGen: Extracting Knowledge Graphs from Plain Text with Language Models." arXiv:2502.09956
2. Edge, D., et al. (2024). "From Local to Global: A Graph RAG Approach to Query-Focused Summarization." arXiv:2404.16130
3. [Microsoft GraphRAG Documentation](https://microsoft.github.io/graphrag)
4. [KGGen GitHub Repository](https://github.com/stair-lab/kg-gen)
5. [FAISS Documentation](https://faiss.ai)
