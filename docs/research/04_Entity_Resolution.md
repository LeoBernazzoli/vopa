# Entity Resolution 6-Gate Pipeline Research Documentation

## Overview

Entity resolution (also called record linkage, deduplication, or coreference resolution) is the process of identifying different references to the same real-world entity. In PCVM, this is critical for merging duplicate concepts and building a clean knowledge graph.

## The 6-Gate Pipeline Architecture

The PRD specifies a 6-gate pipeline for concept deduplication:

```
Raw Concepts → [Gate 1: Exact Match]
            → [Gate 2: Embedding Similarity High (≥0.85)]
            → [Gate 3: Embedding Similarity Medium (0.70-0.85)]
            → [Gate 4: Poincaré Hierarchy]
            → [Gate 5: Substring/Compound]
            → [Gate 6: LLM Verification]
            → Deduplicated Concepts
```

## Gate 1: Exact Match

**Purpose**: Fast elimination of obvious duplicates

```python
class Gate1_ExactMatch:
    """Gate 1: Case-insensitive exact matching."""

    def __init__(self):
        self.seen = {}

    def process(self, concept: str) -> Tuple[bool, str]:
        """
        Check for exact match after normalization.
        Returns (is_duplicate, canonical_form).
        """
        normalized = self.normalize(concept)

        if normalized in self.seen:
            return True, self.seen[normalized]

        self.seen[normalized] = concept
        return False, concept

    def normalize(self, text: str) -> str:
        """Normalize for exact matching."""
        # Lowercase
        text = text.lower()
        # Remove punctuation
        text = re.sub(r'[^\w\s]', '', text)
        # Collapse whitespace
        text = ' '.join(text.split())
        return text
```

## Gate 2: High Embedding Similarity (≥0.85)

**Purpose**: Merge concepts that are semantically near-identical

```python
class Gate2_HighSimilarity:
    """Gate 2: High-confidence embedding similarity."""

    def __init__(self, embedding_model, threshold=0.85):
        self.model = embedding_model
        self.threshold = threshold
        self.index = None  # FAISS index
        self.concepts = []

    def build_index(self, concepts: List[str]):
        """Build FAISS index for similarity search."""
        embeddings = self.model.encode(concepts)
        embeddings = embeddings / np.linalg.norm(embeddings, axis=1, keepdims=True)

        self.index = faiss.IndexFlatIP(embeddings.shape[1])
        self.index.add(embeddings.astype('float32'))
        self.concepts = concepts

    def find_duplicates(self, concept: str) -> List[Tuple[str, float]]:
        """Find high-similarity matches for a concept."""
        embedding = self.model.encode([concept])
        embedding = embedding / np.linalg.norm(embedding)

        # Search for similar concepts
        D, I = self.index.search(embedding.astype('float32'), k=10)

        duplicates = []
        for idx, sim in zip(I[0], D[0]):
            if sim >= self.threshold and self.concepts[idx] != concept:
                duplicates.append((self.concepts[idx], float(sim)))

        return duplicates
```

## Gate 3: Medium Embedding Similarity (0.70-0.85)

**Purpose**: Flag potential duplicates for further analysis

```python
class Gate3_MediumSimilarity:
    """Gate 3: Medium similarity - needs additional verification."""

    def __init__(self, embedding_model, low_threshold=0.70, high_threshold=0.85):
        self.model = embedding_model
        self.low = low_threshold
        self.high = high_threshold

    def find_candidates(self, concept: str, all_concepts: List[str]) -> List[Tuple[str, float]]:
        """Find concepts in medium similarity range."""
        embedding = self.model.encode([concept])
        all_embeddings = self.model.encode(all_concepts)

        # Normalize for cosine similarity
        embedding = embedding / np.linalg.norm(embedding)
        all_embeddings = all_embeddings / np.linalg.norm(all_embeddings, axis=1, keepdims=True)

        similarities = np.dot(all_embeddings, embedding.T).flatten()

        candidates = []
        for i, sim in enumerate(similarities):
            if self.low <= sim < self.high and all_concepts[i] != concept:
                candidates.append((all_concepts[i], float(sim)))

        return sorted(candidates, key=lambda x: -x[1])
```

## Gate 4: Poincaré Hierarchy Detection

**Purpose**: Detect parent-child relationships via hyperbolic embeddings

(See detailed documentation in `02_Poincare_Embeddings.md`)

```python
class Gate4_PoincareHierarchy:
    """Gate 4: Hierarchy detection via Poincaré embeddings."""

    def __init__(self, poincare_model, threshold=0.3):
        self.model = poincare_model
        self.threshold = threshold

    def check_hierarchy(self, concept_a: str, concept_b: str) -> Tuple[bool, str, str]:
        """
        Check if concepts have parent-child relationship.
        Returns (has_relationship, parent, child).
        """
        try:
            norm_a = np.linalg.norm(self.model.kv[concept_a])
            norm_b = np.linalg.norm(self.model.kv[concept_b])

            if norm_a < norm_b - self.threshold:
                return True, concept_a, concept_b  # a is parent of b
            elif norm_b < norm_a - self.threshold:
                return True, concept_b, concept_a  # b is parent of a

            return False, None, None

        except KeyError:
            return False, None, None
```

## Gate 5: Substring and Compound Noun Analysis

**Purpose**: Detect hierarchical relationships via linguistic patterns

### Substring Containment Rules

```python
class SubstringAnalyzer:
    """Analyze substring containment for hierarchy detection."""

    def is_substring_hierarchy(self, short: str, long: str) -> bool:
        """
        Check if short concept is parent of long concept via substring.
        e.g., "learning" is parent of "machine learning"
        """
        short_norm = short.lower().strip()
        long_norm = long.lower().strip()

        # Check if short is contained in long
        if short_norm in long_norm and short_norm != long_norm:
            # Verify it's a word boundary, not just substring
            words_long = set(long_norm.split())
            words_short = set(short_norm.split())

            if words_short.issubset(words_long):
                return True

        return False

    def find_common_parent(self, concepts: List[str]) -> Optional[str]:
        """Find common parent concept from list."""
        # Sort by length (shortest first)
        sorted_concepts = sorted(concepts, key=len)

        for potential_parent in sorted_concepts:
            children = [c for c in concepts if self.is_substring_hierarchy(potential_parent, c)]
            if len(children) >= 2:
                return potential_parent

        return None
```

### Compound Noun Analysis

```python
import spacy

class CompoundNounAnalyzer:
    """Analyze compound nouns for head/modifier extraction."""

    def __init__(self):
        self.nlp = spacy.load("en_core_web_sm")

    def extract_head_modifier(self, compound: str) -> Tuple[str, List[str]]:
        """
        Extract head noun and modifiers from compound.
        e.g., "machine learning algorithm" → head="algorithm", modifiers=["machine", "learning"]
        """
        doc = self.nlp(compound)

        # Find the root/head noun
        head = None
        modifiers = []

        for token in doc:
            if token.dep_ == "ROOT" or token.dep_ == "compound":
                if token.pos_ == "NOUN":
                    if head is None:
                        head = token.text
                    else:
                        # The rightmost noun is typically the head
                        modifiers.append(head)
                        head = token.text
            elif token.pos_ in ["ADJ", "NOUN"] and token.dep_ in ["amod", "compound"]:
                modifiers.append(token.text)

        # If no clear head found, use last word
        if head is None and len(doc) > 0:
            for token in reversed(doc):
                if token.pos_ == "NOUN":
                    head = token.text
                    modifiers = [t.text for t in doc if t.text != head and t.pos_ in ["ADJ", "NOUN"]]
                    break

        return head, modifiers

    def is_compound_specialization(self, general: str, specific: str) -> bool:
        """
        Check if specific is a specialization of general.
        e.g., "algorithm" → "sorting algorithm" is specialization
        """
        general_head, _ = self.extract_head_modifier(general)
        specific_head, specific_mods = self.extract_head_modifier(specific)

        # If heads match and specific has more modifiers, it's a specialization
        if general_head and specific_head:
            if general_head.lower() == specific_head.lower():
                if len(specific_mods) > 0:
                    return True

        # Or if general is contained as a component
        if general.lower() in specific.lower():
            return True

        return False
```

### Gate 5 Implementation

```python
class Gate5_SubstringCompound:
    """Gate 5: Substring containment and compound noun analysis."""

    def __init__(self):
        self.substring_analyzer = SubstringAnalyzer()
        self.compound_analyzer = CompoundNounAnalyzer()

    def analyze_pair(self, concept_a: str, concept_b: str) -> Dict[str, Any]:
        """
        Analyze pair for substring/compound relationships.
        """
        result = {
            "relationship": None,
            "parent": None,
            "child": None,
            "confidence": 0.0
        }

        # Check substring containment
        if self.substring_analyzer.is_substring_hierarchy(concept_a, concept_b):
            result["relationship"] = "substring_parent"
            result["parent"] = concept_a
            result["child"] = concept_b
            result["confidence"] = 0.9
            return result

        if self.substring_analyzer.is_substring_hierarchy(concept_b, concept_a):
            result["relationship"] = "substring_parent"
            result["parent"] = concept_b
            result["child"] = concept_a
            result["confidence"] = 0.9
            return result

        # Check compound specialization
        if self.compound_analyzer.is_compound_specialization(concept_a, concept_b):
            result["relationship"] = "compound_specialization"
            result["parent"] = concept_a
            result["child"] = concept_b
            result["confidence"] = 0.8
            return result

        if self.compound_analyzer.is_compound_specialization(concept_b, concept_a):
            result["relationship"] = "compound_specialization"
            result["parent"] = concept_b
            result["child"] = concept_a
            result["confidence"] = 0.8
            return result

        return result
```

## Gate 6: LLM Verification

**Purpose**: Final verification using LLM for ambiguous cases

```python
class Gate6_LLMVerification:
    """Gate 6: LLM-based verification for uncertain cases."""

    def __init__(self, llm_client, k_voting=3):
        self.llm = llm_client
        self.k = k_voting

    async def verify_duplicate(self, concept_a: str, concept_b: str) -> Tuple[bool, str]:
        """
        Use LLM with k-voting to verify if concepts are duplicates.
        Returns (are_duplicates, canonical_form).
        """
        prompt = f"""Analyze these two concepts and determine if they refer to the same thing:

Concept A: {concept_a}
Concept B: {concept_b}

Respond with EXACTLY one of:
- DUPLICATE: [canonical form] (if same concept, provide best name)
- DIFFERENT: [reason] (if different concepts, explain why)
"""

        votes = {"duplicate": 0, "different": 0}
        canonical_votes = {}

        while abs(votes["duplicate"] - votes["different"]) < self.k:
            response = await self.llm.generate(prompt, temperature=0.3)

            if response.startswith("DUPLICATE:"):
                votes["duplicate"] += 1
                canonical = response.split(":", 1)[1].strip()
                canonical_votes[canonical] = canonical_votes.get(canonical, 0) + 1
            elif response.startswith("DIFFERENT:"):
                votes["different"] += 1

        if votes["duplicate"] > votes["different"]:
            # Return most common canonical form
            canonical = max(canonical_votes, key=canonical_votes.get)
            return True, canonical
        else:
            return False, None

    async def verify_hierarchy(self, concept_a: str, concept_b: str) -> Tuple[str, str, str]:
        """
        Use LLM to verify parent-child relationship.
        Returns (relationship_type, parent, child) or (None, None, None).
        """
        prompt = f"""Analyze the hierarchical relationship between these concepts:

Concept A: {concept_a}
Concept B: {concept_b}

Respond with EXACTLY one of:
- A_PARENT_OF_B: {concept_a} is more general than {concept_b}
- B_PARENT_OF_A: {concept_b} is more general than {concept_a}
- SIBLINGS: Same level of generality
- UNRELATED: No hierarchical relationship
"""

        votes = {}

        while True:
            response = await self.llm.generate(prompt, temperature=0.2)
            relationship = response.split(":")[0].strip()
            votes[relationship] = votes.get(relationship, 0) + 1

            # Check for k-vote lead
            if max(votes.values()) >= self.k:
                winner = max(votes, key=votes.get)
                if winner == "A_PARENT_OF_B":
                    return "parent_child", concept_a, concept_b
                elif winner == "B_PARENT_OF_A":
                    return "parent_child", concept_b, concept_a
                else:
                    return winner, None, None
```

## Complete 6-Gate Pipeline

```python
class SixGatePipeline:
    """Complete 6-gate entity resolution pipeline."""

    def __init__(self, config: PipelineConfig):
        self.gate1 = Gate1_ExactMatch()
        self.gate2 = Gate2_HighSimilarity(config.embedding_model, 0.85)
        self.gate3 = Gate3_MediumSimilarity(config.embedding_model, 0.70, 0.85)
        self.gate4 = Gate4_PoincareHierarchy(config.poincare_model, 0.3)
        self.gate5 = Gate5_SubstringCompound()
        self.gate6 = Gate6_LLMVerification(config.llm_client, k_voting=3)

    async def resolve(self, concepts: List[str]) -> ResolvedConcepts:
        """
        Run complete resolution pipeline.
        Returns deduplicated concepts with hierarchy.
        """
        result = ResolvedConcepts()

        # Build indices
        self.gate2.build_index(concepts)

        for concept in concepts:
            # Gate 1: Exact match
            is_dup, canonical = self.gate1.process(concept)
            if is_dup:
                result.add_merge(concept, canonical, gate=1)
                continue

            # Gate 2: High similarity
            duplicates = self.gate2.find_duplicates(concept)
            if duplicates:
                # Merge with highest similarity match
                result.add_merge(concept, duplicates[0][0], gate=2)
                continue

            # Gate 3: Medium similarity (flag for further analysis)
            candidates = self.gate3.find_candidates(concept, concepts)

            for candidate, sim in candidates:
                # Gate 4: Check Poincaré hierarchy
                has_hier, parent, child = self.gate4.check_hierarchy(concept, candidate)
                if has_hier:
                    result.add_hierarchy(parent, child, gate=4)
                    continue

                # Gate 5: Substring/compound analysis
                analysis = self.gate5.analyze_pair(concept, candidate)
                if analysis["relationship"]:
                    result.add_hierarchy(analysis["parent"], analysis["child"], gate=5)
                    continue

                # Gate 6: LLM verification
                is_dup, canonical = await self.gate6.verify_duplicate(concept, candidate)
                if is_dup:
                    result.add_merge(concept, canonical, gate=6)

            # If no duplicates found, add as unique concept
            if concept not in result.merged:
                result.add_unique(concept)

        return result
```

## Hypernymy Detection Patterns

Additional patterns for detecting hypernym (is-a) relationships:

```python
HYPERNYMY_PATTERNS = [
    # "X is a type of Y"
    r"(.+?) is a (?:type|kind|form|sort|variety) of (.+)",

    # "X such as Y"
    r"(.+?) such as (.+)",

    # "X including Y"
    r"(.+?) including (.+)",

    # "X, a type of Y"
    r"(.+?), a (?:type|kind|form) of (.+)",

    # "X (also known as Y)"
    r"(.+?) \(also (?:known|called|referred to) as (.+?)\)",
]

def detect_hypernymy_from_text(text: str) -> List[Tuple[str, str]]:
    """Extract hypernym-hyponym pairs from text using patterns."""
    pairs = []

    for pattern in HYPERNYMY_PATTERNS:
        matches = re.findall(pattern, text, re.IGNORECASE)
        for match in matches:
            hypernym, hyponym = match
            pairs.append((hypernym.strip(), hyponym.strip()))

    return pairs
```

## Performance Optimization

### FAISS Index Configuration

```python
def create_optimized_faiss_index(embeddings: np.ndarray, n_concepts: int):
    """Create optimized FAISS index based on dataset size."""

    dim = embeddings.shape[1]

    if n_concepts < 10000:
        # For small datasets, use flat index (exact search)
        index = faiss.IndexFlatIP(dim)
    elif n_concepts < 100000:
        # For medium datasets, use IVF with flat quantizer
        nlist = int(np.sqrt(n_concepts))
        quantizer = faiss.IndexFlatIP(dim)
        index = faiss.IndexIVFFlat(quantizer, dim, nlist, faiss.METRIC_INNER_PRODUCT)
        index.train(embeddings)
        index.nprobe = 10
    else:
        # For large datasets, use IVF with PQ
        nlist = int(np.sqrt(n_concepts))
        m = 8  # number of subvectors
        quantizer = faiss.IndexFlatIP(dim)
        index = faiss.IndexIVFPQ(quantizer, dim, nlist, m, 8)
        index.train(embeddings)
        index.nprobe = 20

    index.add(embeddings)
    return index
```

## References

1. [Stanford NLP - Coreference Resolution](https://web.stanford.edu/~jurafsky/slp3/26.pdf)
2. [Neo4j - Text to Knowledge Graph Pipeline](https://neo4j.com/blog/genai/text-to-knowledge-graph-information-extraction-pipeline/)
3. [FAISS Documentation](https://faiss.ai/index.html)
4. Fellbaum, C. (1998). WordNet: An Electronic Lexical Database. MIT Press.
5. Survey on Coreference Resolution (SenticNet)
