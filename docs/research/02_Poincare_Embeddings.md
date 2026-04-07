# Poincaré Embeddings Research Documentation

## Overview

Poincaré embeddings are a method for learning hierarchical representations by embedding data into hyperbolic space rather than Euclidean space. This approach is particularly effective for capturing hierarchical relationships in symbolic data like taxonomies and knowledge graphs.

## Source Papers

1. **Original Paper**: "Poincaré Embeddings for Learning Hierarchical Representations"
   - Authors: Maximilian Nickel, Douwe Kiela (Facebook AI Research)
   - Venue: NeurIPS 2017
   - arXiv: [1705.08039](https://arxiv.org/abs/1705.08039)

2. **Recent Extension**: "Learning Structured Representations with Hyperbolic Embeddings"
   - Venue: NeurIPS 2024
   - Focus: HypStructure regularization for hierarchy-informed learning

## Theoretical Foundation

### Why Hyperbolic Geometry?

**Problem with Euclidean Space**:
- Trees grow exponentially (nodes double at each level)
- Euclidean space grows polynomially with radius
- Embedding hierarchies in Euclidean space requires high dimensions

**Hyperbolic Space Advantage**:
- Space itself grows exponentially with radius
- Perfect match for tree-like structures
- Can embed hierarchies in low dimensions (even 2D)

### The Poincaré Ball Model

The Poincaré ball B^d is defined as:
```
B^d = {x ∈ R^d : ||x|| < 1}
```

**Distance Formula**:
```
d(u, v) = arcosh(1 + 2 * ||u - v||² / ((1 - ||u||²)(1 - ||v||²)))
```

**Key Properties**:
- Distance increases rapidly near the boundary
- Center represents root/general concepts
- Edges represent leaves/specific concepts

### Hierarchy Indication via Norms

**Critical Insight for PCVM**: The hyperbolic norm indicates position in hierarchy:

| Norm Range | Position | Interpretation |
|------------|----------|----------------|
| 0.0 - 0.3 | Near center | Root/general concepts |
| 0.3 - 0.6 | Middle | Intermediate concepts |
| 0.6 - 0.9 | Near edge | Specific concepts |
| > 0.9 | Edge | Highly specific/leaf concepts |

**Threshold for Parent-Child Detection** (from PRD):
- If `||v_parent|| < ||v_child|| - 0.3`, indicates parent-child relationship
- The 0.3 threshold provides margin for noise

## Implementation Approaches

### 1. Gensim Implementation

```python
from gensim.models.poincare import PoincareModel

# Training data: list of (parent, child) tuples
relations = [
    ("machine_learning", "supervised_learning"),
    ("supervised_learning", "classification"),
    ("classification", "logistic_regression"),
]

# Train model
model = PoincareModel(relations, size=50, negative=10)
model.train(epochs=100)

# Get embeddings
embedding = model.kv["classification"]

# Check hierarchy via norm
norm = np.linalg.norm(embedding)
print(f"Norm: {norm}")  # Higher = more specific

# Distance between concepts
distance = model.kv.distance("machine_learning", "classification")
```

### 2. PyTorch Implementation

```python
import torch
import torch.nn as nn

class PoincareEmbedding(nn.Module):
    def __init__(self, num_entities, dim, curvature=-1.0):
        super().__init__()
        self.curvature = curvature
        self.embeddings = nn.Embedding(num_entities, dim)
        # Initialize near origin
        self.embeddings.weight.data.uniform_(-0.001, 0.001)

    def distance(self, u, v):
        """Poincaré distance between points."""
        norm_u = torch.clamp(torch.norm(u, dim=-1), max=1-1e-5)
        norm_v = torch.clamp(torch.norm(v, dim=-1), max=1-1e-5)
        diff_norm = torch.norm(u - v, dim=-1)

        numerator = 2 * diff_norm ** 2
        denominator = (1 - norm_u**2) * (1 - norm_v**2)

        return torch.acosh(1 + numerator / denominator)

    def is_parent(self, parent_idx, child_idx, threshold=0.3):
        """Check if parent is ancestor of child via norm comparison."""
        parent_emb = self.embeddings(parent_idx)
        child_emb = self.embeddings(child_idx)

        parent_norm = torch.norm(parent_emb)
        child_norm = torch.norm(child_emb)

        return parent_norm < child_norm - threshold
```

### 3. Training Process

```python
def train_poincare_embeddings(relations, epochs=100, lr=0.01):
    """Train Poincaré embeddings from relation pairs."""

    # Build vocabulary
    entities = set()
    for parent, child in relations:
        entities.add(parent)
        entities.add(child)
    entity_to_idx = {e: i for i, e in enumerate(entities)}

    # Initialize model
    model = PoincareEmbedding(len(entities), dim=50)
    optimizer = RiemannianSGD(model.parameters(), lr=lr)

    for epoch in range(epochs):
        total_loss = 0
        for parent, child in relations:
            p_idx = entity_to_idx[parent]
            c_idx = entity_to_idx[child]

            # Positive sample loss
            pos_dist = model.distance(
                model.embeddings(torch.tensor(p_idx)),
                model.embeddings(torch.tensor(c_idx))
            )

            # Negative sampling
            neg_idx = random.choice(list(entity_to_idx.values()))
            neg_dist = model.distance(
                model.embeddings(torch.tensor(p_idx)),
                model.embeddings(torch.tensor(neg_idx))
            )

            # Margin loss
            loss = F.relu(pos_dist - neg_dist + margin)

            optimizer.zero_grad()
            loss.backward()
            optimizer.step()

            # Project back to ball (important!)
            model.embeddings.weight.data = project_to_ball(
                model.embeddings.weight.data
            )

            total_loss += loss.item()

    return model, entity_to_idx
```

## SPON-Style Hypernymy Detection

SPON (Specialization-Preservation Ordering Network) uses hyperbolic embeddings for hypernymy:

**Key Insight**: In hyperbolic space, hypernyms (more general terms) are closer to the origin.

```python
def detect_hypernymy(embeddings, concept_a, concept_b):
    """
    Detect if concept_a is a hypernym of concept_b.
    Uses norm comparison in hyperbolic space.
    """
    emb_a = embeddings[concept_a]
    emb_b = embeddings[concept_b]

    norm_a = np.linalg.norm(emb_a)
    norm_b = np.linalg.norm(emb_b)

    # If a is closer to origin, it's likely a hypernym
    # Threshold from research: 0.3 margin
    if norm_a < norm_b - 0.3:
        confidence = (norm_b - norm_a) / norm_b
        return True, confidence

    return False, 0.0
```

## Application to PCVM

### Hierarchy Detection Pipeline

```python
class HierarchyDetector:
    def __init__(self, poincare_model):
        self.model = poincare_model
        self.threshold = 0.3

    def build_hierarchy(self, concepts: List[str]) -> Dict[str, List[str]]:
        """Build parent-child hierarchy from concept list."""
        hierarchy = {c: [] for c in concepts}

        for i, parent in enumerate(concepts):
            for child in concepts[i+1:]:
                if self.is_parent_child(parent, child):
                    hierarchy[parent].append(child)

        return hierarchy

    def is_parent_child(self, parent: str, child: str) -> bool:
        """Check parent-child relationship via Poincaré norms."""
        try:
            parent_emb = self.model.kv[parent]
            child_emb = self.model.kv[child]

            parent_norm = np.linalg.norm(parent_emb)
            child_norm = np.linalg.norm(child_emb)

            # Parent should be closer to origin (lower norm)
            # with significant margin
            return parent_norm < child_norm - self.threshold

        except KeyError:
            return False
```

### Integration with 6-Gate Entity Resolution

```python
class Gate4_PoincareHierarchy:
    """Gate 4 of 6-gate pipeline: Poincaré-based hierarchy detection."""

    def __init__(self, poincare_model, threshold=0.3):
        self.model = poincare_model
        self.threshold = threshold

    def should_merge(self, concept_a: str, concept_b: str) -> Tuple[bool, str]:
        """
        Determine if concepts should merge based on hierarchy.
        Returns (should_merge, survivor_concept).
        """
        try:
            norm_a = np.linalg.norm(self.model.kv[concept_a])
            norm_b = np.linalg.norm(self.model.kv[concept_b])

            # Check if one is parent of other
            if norm_a < norm_b - self.threshold:
                # a is parent of b - keep more specific (b)
                return True, concept_b
            elif norm_b < norm_a - self.threshold:
                # b is parent of a - keep more specific (a)
                return True, concept_a

            return False, None

        except KeyError:
            return False, None
```

## Comparison: Euclidean vs Hyperbolic

| Aspect | Euclidean | Hyperbolic (Poincaré) |
|--------|-----------|----------------------|
| Tree embedding distortion | High | Low |
| Dimensions needed | Many (100+) | Few (5-50) |
| Hierarchy detection | Indirect | Direct via norms |
| Training stability | Stable | Requires projection |
| Computational cost | Lower | Higher |
| Best for | Flat relationships | Hierarchical data |

## Performance Benchmarks

From the original paper and subsequent research:

- **WordNet Reconstruction**:
  - Euclidean 200d: 0.823 MAP
  - Poincaré 5d: 0.870 MAP
  - Poincaré 20d: 0.927 MAP

- **HypStructure (2024)**:
  - Classification improvement: +6.6% from geometric structure
  - OOD detection improvement: Significant
  - Lorentz vs Poincaré: Lorentz +4.4% (better numerical stability)

## Best Practices

1. **Dimension Selection**: Start with 50 dimensions, reduce if stable
2. **Initialization**: Initialize embeddings near origin (uniform(-0.001, 0.001))
3. **Projection**: Always project back to ball after gradient updates
4. **Negative Sampling**: Use 5-10 negative samples per positive
5. **Learning Rate**: Lower than Euclidean (0.01-0.1 with Riemannian SGD)
6. **Curvature**: Start with -1.0, tune if needed
7. **Threshold Tuning**: 0.3 is default, validate on held-out hierarchy data

## References

1. Nickel, M., & Kiela, D. (2017). Poincaré Embeddings for Learning Hierarchical Representations. NeurIPS.
2. Nickel, M., & Kiela, D. (2018). Learning Continuous Hierarchies in the Lorentz Model of Hyperbolic Geometry.
3. Sinha, A., et al. (2024). Learning Structured Representations with Hyperbolic Embeddings. NeurIPS.
4. Gensim Poincaré Documentation: https://radimrehurek.com/gensim/models/poincare.html
