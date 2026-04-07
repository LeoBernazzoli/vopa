# Content Chunking for Microlearning - Voice Course Generation

## Executive Summary

This research document provides comprehensive algorithms, data structures, and best practices for automatically chunking educational content into optimal micro-units for voice-based adaptive learning. The focus is on BUILD TIME processing for the SARAG system, transforming documents into voice-deliverable learning segments.

**Key Findings:**
- Optimal working memory capacity: 3-5 chunks (Cowan's "magical number 4")
- Optimal microlearning duration: 3-5 minutes per unit
- Video/audio engagement drops significantly after 6 minutes
- Single learning objective per chunk maximizes retention
- Voice delivery requires ~150 words/minute consideration

---

## 1. Cognitive Load Theory Foundations

### 1.1 Working Memory Constraints

Research consistently shows working memory limitations that directly impact chunking strategy:

| Researcher | Capacity Limit | Duration | Implication |
|------------|----------------|----------|-------------|
| Miller (1956) | 7 +/- 2 items | ~20 seconds | Original estimate, now revised |
| Cowan (2001) | 3-5 items | ~20 seconds | Current consensus for complex info |
| Baddeley (2000) | 4 chunks | Variable | Phonological loop ~2 sec |

**Key Insight**: The limited focus-of-attention capacity averages about 4 chunks in normal adults, not 7. This is critical for voice delivery where learners cannot re-read.

### 1.2 Three Types of Cognitive Load

```python
from dataclasses import dataclass
from enum import Enum
from typing import List, Optional

class CognitiveLoadType(Enum):
    INTRINSIC = "intrinsic"      # Inherent complexity of material
    EXTRANEOUS = "extraneous"    # Load from poor instructional design
    GERMANE = "germane"          # Load contributing to schema formation

@dataclass
class CognitiveLoadProfile:
    """Cognitive load estimation for a content chunk."""
    intrinsic_load: float        # 0.0-1.0: material complexity
    extraneous_load: float       # 0.0-1.0: presentation overhead
    germane_load: float          # 0.0-1.0: learning-productive load
    element_interactivity: int   # Number of interacting elements
    total_load: float = 0.0

    def __post_init__(self):
        self.total_load = self.intrinsic_load + self.extraneous_load + self.germane_load

    def is_overloaded(self, threshold: float = 0.85) -> bool:
        """Check if total cognitive load exceeds safe threshold."""
        return self.total_load > threshold

    def optimization_suggestions(self) -> List[str]:
        """Suggest ways to reduce cognitive load."""
        suggestions = []
        if self.extraneous_load > 0.3:
            suggestions.append("Simplify presentation format")
        if self.element_interactivity > 4:
            suggestions.append("Break into sub-chunks with fewer interacting elements")
        if self.intrinsic_load > 0.7:
            suggestions.append("Provide scaffolding or prerequisite review")
        return suggestions
```

### 1.3 Element Interactivity Estimation

Element interactivity is the key metric for intrinsic cognitive load. Elements that must be processed simultaneously increase load multiplicatively.

```python
import re
from typing import Dict, List, Tuple
import spacy

class ElementInteractivityAnalyzer:
    """
    Analyze element interactivity in educational content.
    Based on Sweller's Cognitive Load Theory.
    """

    def __init__(self, nlp_model: str = "en_core_web_sm"):
        self.nlp = spacy.load(nlp_model)

        # Weights for different element types
        self.element_weights = {
            "concept": 1.0,           # Named concepts/terms
            "relationship": 1.5,       # Connections between concepts
            "procedure_step": 0.8,     # Sequential steps
            "formula": 2.0,            # Mathematical expressions
            "conditional": 1.5,        # If-then relationships
            "example": 0.5,            # Concrete examples (reduce load)
            "definition": 1.2,         # Formal definitions
        }

    def analyze(self, text: str) -> Dict:
        """
        Analyze text for element interactivity.

        Returns:
            {
                "element_count": int,
                "interactivity_score": float,
                "elements": List[Dict],
                "cognitive_load_estimate": float
            }
        """
        doc = self.nlp(text)
        elements = []

        # Extract named entities (concepts)
        for ent in doc.ents:
            elements.append({
                "type": "concept",
                "text": ent.text,
                "weight": self.element_weights["concept"]
            })

        # Extract noun chunks (potential concepts)
        for chunk in doc.noun_chunks:
            if len(chunk.text.split()) <= 4:  # Reasonable concept length
                elements.append({
                    "type": "concept",
                    "text": chunk.text,
                    "weight": self.element_weights["concept"]
                })

        # Detect relationships (verbs connecting entities)
        for token in doc:
            if token.pos_ == "VERB" and token.dep_ in ["ROOT", "relcl"]:
                subj = [child for child in token.children if child.dep_ == "nsubj"]
                obj = [child for child in token.children if child.dep_ in ["dobj", "attr"]]
                if subj and obj:
                    elements.append({
                        "type": "relationship",
                        "text": f"{subj[0].text} -> {token.text} -> {obj[0].text}",
                        "weight": self.element_weights["relationship"]
                    })

        # Detect formulas/equations
        formula_patterns = [
            r'\b[A-Za-z]\s*=\s*[^.]+',  # x = something
            r'\d+\s*[\+\-\*\/]\s*\d+',   # arithmetic
            r'[A-Za-z]+\([^)]+\)',        # function notation
        ]
        for pattern in formula_patterns:
            matches = re.findall(pattern, text)
            for match in matches:
                elements.append({
                    "type": "formula",
                    "text": match,
                    "weight": self.element_weights["formula"]
                })

        # Detect conditional statements
        conditional_patterns = [
            r'\bif\b.*\bthen\b',
            r'\bwhen\b.*\b(will|does|is)\b',
            r'\bunless\b',
        ]
        for pattern in conditional_patterns:
            if re.search(pattern, text.lower()):
                elements.append({
                    "type": "conditional",
                    "text": "conditional relationship detected",
                    "weight": self.element_weights["conditional"]
                })

        # Calculate interactivity score
        total_weight = sum(e["weight"] for e in elements)
        unique_concepts = len(set(e["text"] for e in elements if e["type"] == "concept"))

        # Interactivity increases non-linearly with element count
        interactivity_score = total_weight * (1 + 0.1 * max(0, unique_concepts - 4))

        # Estimate cognitive load (normalized 0-1)
        cognitive_load = min(1.0, interactivity_score / 15.0)

        return {
            "element_count": len(elements),
            "unique_concepts": unique_concepts,
            "interactivity_score": interactivity_score,
            "elements": elements,
            "cognitive_load_estimate": cognitive_load,
            "recommended_max_elements": 4 if cognitive_load > 0.6 else 6
        }
```

---

## 2. Text Segmentation Algorithms

### 2.1 TextTiling Implementation

TextTiling (Hearst, 1997) detects topic boundaries based on lexical cohesion.

```python
import numpy as np
from typing import List, Tuple
from collections import Counter
import re

class TextTilingChunker:
    """
    TextTiling algorithm for topic-based text segmentation.
    Identifies topic shifts based on vocabulary changes.
    """

    def __init__(
        self,
        window_size: int = 20,      # Sentences per window
        step_size: int = 10,         # Sentences to slide
        smoothing_rounds: int = 2,
        threshold_multiplier: float = 1.0
    ):
        self.window_size = window_size
        self.step_size = step_size
        self.smoothing_rounds = smoothing_rounds
        self.threshold_multiplier = threshold_multiplier

    def segment(self, text: str) -> List[str]:
        """
        Segment text into topically coherent chunks.

        Returns list of text segments.
        """
        # Tokenize into sentences
        sentences = self._split_sentences(text)

        if len(sentences) < self.window_size * 2:
            return [text]  # Too short to segment

        # Calculate lexical similarity scores
        scores = self._calculate_similarity_scores(sentences)

        # Smooth scores
        smoothed_scores = self._smooth_scores(scores)

        # Find valleys (topic boundaries)
        boundaries = self._find_boundaries(smoothed_scores)

        # Create segments
        segments = self._create_segments(sentences, boundaries)

        return segments

    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences."""
        # Simple sentence splitting
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    def _tokenize(self, text: str) -> List[str]:
        """Tokenize text into words."""
        words = re.findall(r'\b[a-zA-Z]{3,}\b', text.lower())
        # Remove common stopwords
        stopwords = {'the', 'a', 'an', 'is', 'are', 'was', 'were', 'be', 'been',
                     'being', 'have', 'has', 'had', 'do', 'does', 'did', 'will',
                     'would', 'could', 'should', 'may', 'might', 'must', 'shall',
                     'can', 'need', 'dare', 'ought', 'used', 'to', 'of', 'in',
                     'for', 'on', 'with', 'at', 'by', 'from', 'as', 'into',
                     'through', 'during', 'before', 'after', 'above', 'below',
                     'between', 'under', 'again', 'further', 'then', 'once',
                     'and', 'but', 'or', 'nor', 'so', 'yet', 'both', 'either',
                     'neither', 'not', 'only', 'own', 'same', 'than', 'too',
                     'very', 'just', 'also', 'now', 'here', 'there', 'when',
                     'where', 'why', 'how', 'all', 'each', 'every', 'both',
                     'few', 'more', 'most', 'other', 'some', 'such', 'no',
                     'any', 'this', 'that', 'these', 'those', 'what', 'which',
                     'who', 'whom', 'whose', 'it', 'its', 'they', 'them',
                     'their', 'he', 'him', 'his', 'she', 'her', 'hers', 'we',
                     'us', 'our', 'you', 'your', 'i', 'me', 'my'}
        return [w for w in words if w not in stopwords]

    def _calculate_similarity_scores(self, sentences: List[str]) -> List[float]:
        """Calculate cohesion scores between adjacent windows."""
        scores = []

        for i in range(0, len(sentences) - self.window_size, self.step_size):
            # Get two adjacent windows
            window1 = ' '.join(sentences[i:i + self.window_size // 2])
            window2 = ' '.join(sentences[i + self.window_size // 2:i + self.window_size])

            # Tokenize windows
            tokens1 = Counter(self._tokenize(window1))
            tokens2 = Counter(self._tokenize(window2))

            # Calculate cosine similarity
            similarity = self._cosine_similarity(tokens1, tokens2)
            scores.append(similarity)

        return scores

    def _cosine_similarity(self, counter1: Counter, counter2: Counter) -> float:
        """Calculate cosine similarity between two word frequency counters."""
        all_words = set(counter1.keys()) | set(counter2.keys())

        if not all_words:
            return 0.0

        vec1 = np.array([counter1.get(w, 0) for w in all_words])
        vec2 = np.array([counter2.get(w, 0) for w in all_words])

        dot_product = np.dot(vec1, vec2)
        norm1 = np.linalg.norm(vec1)
        norm2 = np.linalg.norm(vec2)

        if norm1 == 0 or norm2 == 0:
            return 0.0

        return dot_product / (norm1 * norm2)

    def _smooth_scores(self, scores: List[float]) -> List[float]:
        """Apply smoothing to reduce noise."""
        smoothed = scores.copy()

        for _ in range(self.smoothing_rounds):
            new_smoothed = []
            for i in range(len(smoothed)):
                if i == 0:
                    new_smoothed.append((smoothed[i] + smoothed[i + 1]) / 2)
                elif i == len(smoothed) - 1:
                    new_smoothed.append((smoothed[i - 1] + smoothed[i]) / 2)
                else:
                    new_smoothed.append((smoothed[i - 1] + smoothed[i] + smoothed[i + 1]) / 3)
            smoothed = new_smoothed

        return smoothed

    def _find_boundaries(self, scores: List[float]) -> List[int]:
        """Find valleys in similarity scores (topic boundaries)."""
        if len(scores) < 3:
            return []

        # Calculate depth scores (valley depth)
        depth_scores = []
        for i in range(1, len(scores) - 1):
            # Find peaks on either side
            left_peak = max(scores[:i])
            right_peak = max(scores[i + 1:])
            depth = (left_peak + right_peak) / 2 - scores[i]
            depth_scores.append((i, depth))

        # Set threshold based on mean and std of depths
        depths = [d for _, d in depth_scores]
        mean_depth = np.mean(depths)
        std_depth = np.std(depths)
        threshold = mean_depth + std_depth * self.threshold_multiplier

        # Select boundaries above threshold
        boundaries = [i for i, d in depth_scores if d > threshold]

        return boundaries

    def _create_segments(
        self,
        sentences: List[str],
        boundaries: List[int]
    ) -> List[str]:
        """Create text segments based on boundaries."""
        # Convert boundary indices to sentence indices
        sentence_boundaries = [b * self.step_size + self.window_size // 2
                              for b in boundaries]

        segments = []
        start = 0

        for boundary in sentence_boundaries:
            if boundary > start and boundary < len(sentences):
                segment = ' '.join(sentences[start:boundary])
                if segment.strip():
                    segments.append(segment)
                start = boundary

        # Add final segment
        if start < len(sentences):
            segment = ' '.join(sentences[start:])
            if segment.strip():
                segments.append(segment)

        return segments
```

### 2.2 Semantic Chunking with Sentence Transformers

Modern approach using neural embeddings for semantic boundary detection.

```python
from sentence_transformers import SentenceTransformer
import numpy as np
from typing import List, Dict, Tuple, Optional
from dataclasses import dataclass

@dataclass
class SemanticChunk:
    """A semantically coherent text chunk."""
    content: str
    start_sentence: int
    end_sentence: int
    coherence_score: float
    topic_embedding: Optional[np.ndarray] = None

class SemanticMicroChunker:
    """
    Advanced semantic chunking for microlearning content.
    Uses sentence embeddings to detect natural topic boundaries.
    """

    def __init__(
        self,
        model_name: str = "all-MiniLM-L6-v2",
        similarity_threshold: float = 0.65,
        min_chunk_sentences: int = 3,
        max_chunk_sentences: int = 15,
        target_chunk_words: int = 450,  # ~3 minutes at 150 wpm
    ):
        self.model = SentenceTransformer(model_name)
        self.similarity_threshold = similarity_threshold
        self.min_chunk_sentences = min_chunk_sentences
        self.max_chunk_sentences = max_chunk_sentences
        self.target_chunk_words = target_chunk_words

    def chunk(self, text: str) -> List[SemanticChunk]:
        """
        Chunk text into semantically coherent micro-units.
        """
        # Split into sentences
        sentences = self._split_sentences(text)

        if len(sentences) <= self.min_chunk_sentences:
            return [SemanticChunk(
                content=text,
                start_sentence=0,
                end_sentence=len(sentences),
                coherence_score=1.0
            )]

        # Embed all sentences
        embeddings = self.model.encode(sentences)

        # Calculate similarity between adjacent sentences
        similarities = self._calculate_adjacent_similarities(embeddings)

        # Find optimal break points
        break_points = self._find_optimal_breaks(
            sentences, similarities, embeddings
        )

        # Create chunks
        chunks = self._create_chunks(sentences, break_points, embeddings)

        return chunks

    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences, preserving structure."""
        import re
        # Handle common abbreviations
        text = re.sub(r'(Mr|Mrs|Ms|Dr|Prof|Sr|Jr|vs|etc|e\.g|i\.e)\.', r'\1<DOT>', text)
        sentences = re.split(r'(?<=[.!?])\s+', text)
        sentences = [s.replace('<DOT>', '.').strip() for s in sentences if s.strip()]
        return sentences

    def _calculate_adjacent_similarities(
        self,
        embeddings: np.ndarray
    ) -> List[float]:
        """Calculate cosine similarity between adjacent sentence embeddings."""
        similarities = []
        for i in range(len(embeddings) - 1):
            sim = np.dot(embeddings[i], embeddings[i + 1]) / (
                np.linalg.norm(embeddings[i]) * np.linalg.norm(embeddings[i + 1])
            )
            similarities.append(float(sim))
        return similarities

    def _find_optimal_breaks(
        self,
        sentences: List[str],
        similarities: List[float],
        embeddings: np.ndarray
    ) -> List[int]:
        """Find optimal break points considering multiple factors."""
        n = len(sentences)
        break_points = []

        current_chunk_start = 0
        current_word_count = 0

        for i, sentence in enumerate(sentences):
            word_count = len(sentence.split())
            current_word_count += word_count

            # Check if we should break here
            should_break = False

            # Condition 1: Semantic shift (low similarity)
            if i < len(similarities) and similarities[i] < self.similarity_threshold:
                # Only break if minimum size met
                chunk_size = i - current_chunk_start + 1
                if chunk_size >= self.min_chunk_sentences:
                    should_break = True

            # Condition 2: Exceeded target word count
            if current_word_count >= self.target_chunk_words:
                chunk_size = i - current_chunk_start + 1
                if chunk_size >= self.min_chunk_sentences:
                    should_break = True

            # Condition 3: Maximum chunk size reached
            chunk_size = i - current_chunk_start + 1
            if chunk_size >= self.max_chunk_sentences:
                should_break = True

            if should_break and i < n - 1:
                break_points.append(i + 1)
                current_chunk_start = i + 1
                current_word_count = 0

        return break_points

    def _create_chunks(
        self,
        sentences: List[str],
        break_points: List[int],
        embeddings: np.ndarray
    ) -> List[SemanticChunk]:
        """Create semantic chunks from sentences and break points."""
        chunks = []
        starts = [0] + break_points
        ends = break_points + [len(sentences)]

        for start, end in zip(starts, ends):
            chunk_sentences = sentences[start:end]
            content = ' '.join(chunk_sentences)

            # Calculate chunk coherence (average internal similarity)
            if end - start > 1:
                chunk_embeddings = embeddings[start:end]
                coherence = self._calculate_coherence(chunk_embeddings)
            else:
                coherence = 1.0

            # Calculate topic embedding (centroid)
            topic_embedding = np.mean(embeddings[start:end], axis=0)

            chunks.append(SemanticChunk(
                content=content,
                start_sentence=start,
                end_sentence=end,
                coherence_score=coherence,
                topic_embedding=topic_embedding
            ))

        return chunks

    def _calculate_coherence(self, embeddings: np.ndarray) -> float:
        """Calculate internal coherence of a chunk."""
        n = len(embeddings)
        if n <= 1:
            return 1.0

        # Calculate centroid
        centroid = np.mean(embeddings, axis=0)

        # Average similarity to centroid
        similarities = []
        for emb in embeddings:
            sim = np.dot(emb, centroid) / (np.linalg.norm(emb) * np.linalg.norm(centroid))
            similarities.append(sim)

        return float(np.mean(similarities))
```

---

## 3. Microlearning Design Principles

### 3.1 Optimal Duration Research

Research consensus on microlearning duration:

| Source | Recommended Duration | Context |
|--------|---------------------|---------|
| edX Research (2014) | < 6 minutes | Video engagement drops sharply |
| Coursera Analysis | 5-7 minutes | Optimal completion rates |
| Corporate Training | 3-5 minutes | Mobile learning preference |
| Cognitive Science | 2-4 minutes | Working memory refresh |

```python
@dataclass
class MicrolearningConstraints:
    """Research-based constraints for microlearning units."""

    # Duration constraints (in seconds)
    MIN_DURATION_SECONDS: int = 60      # Minimum to convey meaningful content
    TARGET_DURATION_SECONDS: int = 180  # 3 minutes - optimal engagement
    MAX_DURATION_SECONDS: int = 360     # 6 minutes - hard limit

    # Word count (at ~150 words/minute speaking rate)
    MIN_WORDS: int = 150
    TARGET_WORDS: int = 450
    MAX_WORDS: int = 900

    # Learning objective constraints
    MAX_OBJECTIVES_PER_UNIT: int = 1    # Single objective per chunk
    MAX_CONCEPTS_PER_UNIT: int = 4      # Cowan's limit

    # Structural constraints
    MIN_SENTENCES: int = 5
    MAX_SENTENCES: int = 20

    @classmethod
    def estimate_duration(cls, word_count: int, speaking_rate: int = 150) -> int:
        """Estimate audio duration in seconds."""
        return int(word_count / speaking_rate * 60)

    @classmethod
    def estimate_words_for_duration(cls, duration_seconds: int, speaking_rate: int = 150) -> int:
        """Estimate word count for target duration."""
        return int(duration_seconds / 60 * speaking_rate)
```

### 3.2 Single Learning Objective Extraction

Each microlearning chunk should address exactly one learning objective.

```python
from typing import List, Optional, Tuple
import re

class LearningObjectiveExtractor:
    """
    Extract and validate single learning objective per chunk.
    Aligns with Bloom's Taxonomy levels.
    """

    BLOOMS_VERBS = {
        "remember": ["define", "list", "recall", "identify", "name", "state", "describe"],
        "understand": ["explain", "summarize", "interpret", "classify", "compare", "discuss"],
        "apply": ["apply", "demonstrate", "implement", "use", "execute", "solve"],
        "analyze": ["analyze", "differentiate", "examine", "compare", "contrast", "investigate"],
        "evaluate": ["evaluate", "assess", "justify", "critique", "judge", "recommend"],
        "create": ["create", "design", "develop", "construct", "produce", "formulate"]
    }

    def extract_objective(self, chunk_content: str) -> Optional[dict]:
        """
        Extract the primary learning objective from content.

        Returns:
            {
                "objective_text": str,
                "bloom_level": str,
                "action_verb": str,
                "knowledge_component": str,
                "confidence": float
            }
        """
        # Look for explicit objective markers
        objective_patterns = [
            r"(?:learning objective|objective|goal|aim):\s*(.+?)(?:\.|$)",
            r"(?:by the end|after this).*(?:you will|learners will|students will)\s*(.+?)(?:\.|$)",
            r"(?:this section|this unit|this lesson)\s*(?:covers|teaches|explains)\s*(.+?)(?:\.|$)",
        ]

        for pattern in objective_patterns:
            match = re.search(pattern, chunk_content.lower())
            if match:
                objective_text = match.group(1).strip()
                return self._parse_objective(objective_text)

        # Infer objective from content structure
        return self._infer_objective(chunk_content)

    def _parse_objective(self, objective_text: str) -> dict:
        """Parse explicit objective text."""
        objective_text = objective_text.lower()

        # Find Bloom's level verb
        bloom_level = "understand"  # Default
        action_verb = None

        for level, verbs in self.BLOOMS_VERBS.items():
            for verb in verbs:
                if verb in objective_text:
                    bloom_level = level
                    action_verb = verb
                    break
            if action_verb:
                break

        # Extract knowledge component (what follows the verb)
        knowledge_component = objective_text
        if action_verb:
            parts = objective_text.split(action_verb, 1)
            if len(parts) > 1:
                knowledge_component = parts[1].strip()

        return {
            "objective_text": objective_text,
            "bloom_level": bloom_level,
            "action_verb": action_verb or "understand",
            "knowledge_component": knowledge_component,
            "confidence": 0.9 if action_verb else 0.6
        }

    def _infer_objective(self, content: str) -> dict:
        """Infer learning objective from content when not explicit."""
        content_lower = content.lower()

        # Check for definition patterns
        if re.search(r"\bis defined as\b|\bmeans\b|\brefers to\b", content_lower):
            return {
                "objective_text": "Define key terminology",
                "bloom_level": "remember",
                "action_verb": "define",
                "knowledge_component": "terminology and definitions",
                "confidence": 0.5
            }

        # Check for process/procedure patterns
        if re.search(r"\bsteps?\b|\bprocess\b|\bprocedure\b|\bfirst.*then\b", content_lower):
            return {
                "objective_text": "Apply procedural knowledge",
                "bloom_level": "apply",
                "action_verb": "apply",
                "knowledge_component": "procedure or process",
                "confidence": 0.5
            }

        # Check for comparison patterns
        if re.search(r"\bcompare\b|\bcontrast\b|\bdifference\b|\bsimilar\b", content_lower):
            return {
                "objective_text": "Compare and contrast concepts",
                "bloom_level": "analyze",
                "action_verb": "compare",
                "knowledge_component": "conceptual relationships",
                "confidence": 0.5
            }

        # Default: understand conceptual content
        return {
            "objective_text": "Understand conceptual content",
            "bloom_level": "understand",
            "action_verb": "explain",
            "knowledge_component": "core concepts",
            "confidence": 0.3
        }

    def validate_single_objective(self, chunk_content: str) -> Tuple[bool, str]:
        """
        Validate that chunk has single, clear learning objective.

        Returns:
            (is_valid, message)
        """
        objective = self.extract_objective(chunk_content)

        if objective["confidence"] < 0.4:
            return False, "Learning objective unclear - consider adding explicit objective statement"

        # Check for multiple topic indicators
        topic_shifts = self._count_topic_shifts(chunk_content)
        if topic_shifts > 2:
            return False, f"Multiple topics detected ({topic_shifts}) - chunk should focus on single objective"

        return True, f"Single objective validated: {objective['objective_text']}"

    def _count_topic_shifts(self, content: str) -> int:
        """Count potential topic shifts in content."""
        shift_indicators = [
            r"\banother\s+(?:topic|concept|idea)\b",
            r"\bnow\s+let's\s+(?:discuss|look at|consider)\b",
            r"\bmoving\s+on\s+to\b",
            r"\bnext\s*,\s*we\b",
            r"\badditionally\s*,\s*(?:there|we)\b",
        ]

        count = 0
        content_lower = content.lower()
        for pattern in shift_indicators:
            count += len(re.findall(pattern, content_lower))

        return count
```

---

## 4. Voice-Specific Chunking

### 4.1 Prosodic Boundary Detection

Voice delivery requires natural pause points aligned with prosodic structure.

```python
from typing import List, Dict, Tuple
import re

class ProsodicBoundaryDetector:
    """
    Detect natural prosodic boundaries for voice delivery.
    Identifies where speakers naturally pause.
    """

    def __init__(self):
        # Pause duration weights (relative scale)
        self.pause_weights = {
            "sentence_end": 1.0,        # Full stop
            "clause_boundary": 0.6,     # Comma, semicolon
            "list_item": 0.4,           # Items in a list
            "parenthetical": 0.5,       # Parenthetical phrases
            "quotation": 0.7,           # Quote boundaries
            "paragraph_end": 1.5,       # Paragraph breaks
            "section_end": 2.0,         # Section breaks
        }

    def detect_boundaries(self, text: str) -> List[Dict]:
        """
        Detect prosodic boundaries in text.

        Returns list of:
            {
                "position": int,
                "type": str,
                "pause_weight": float,
                "ssml_break": str  # SSML break time suggestion
            }
        """
        boundaries = []

        # Sentence boundaries
        for match in re.finditer(r'[.!?](?=\s|$)', text):
            boundaries.append({
                "position": match.end(),
                "type": "sentence_end",
                "pause_weight": self.pause_weights["sentence_end"],
                "ssml_break": '<break time="500ms"/>'
            })

        # Clause boundaries (commas in complex sentences)
        for match in re.finditer(r',(?=\s+(?:and|but|or|so|yet|which|who|that|because|although|while)\s)', text):
            boundaries.append({
                "position": match.end(),
                "type": "clause_boundary",
                "pause_weight": self.pause_weights["clause_boundary"],
                "ssml_break": '<break time="300ms"/>'
            })

        # Semicolons and colons
        for match in re.finditer(r'[;:](?=\s)', text):
            boundaries.append({
                "position": match.end(),
                "type": "clause_boundary",
                "pause_weight": self.pause_weights["clause_boundary"],
                "ssml_break": '<break time="400ms"/>'
            })

        # Paragraph boundaries
        for match in re.finditer(r'\n\s*\n', text):
            boundaries.append({
                "position": match.end(),
                "type": "paragraph_end",
                "pause_weight": self.pause_weights["paragraph_end"],
                "ssml_break": '<break time="750ms"/>'
            })

        # Sort by position
        boundaries.sort(key=lambda x: x["position"])

        return boundaries

    def suggest_chunk_boundaries(
        self,
        text: str,
        target_duration_seconds: int = 180
    ) -> List[int]:
        """
        Suggest optimal chunk boundaries for voice delivery.
        Aligns with natural prosodic breaks.
        """
        boundaries = self.detect_boundaries(text)
        words = text.split()
        total_words = len(words)

        # Estimate words per chunk
        words_per_chunk = int(target_duration_seconds / 60 * 150)

        suggested_breaks = []
        word_count = 0
        last_strong_boundary = 0

        for i, word in enumerate(words):
            word_count += 1

            # Check if we're at a boundary
            char_position = len(' '.join(words[:i+1]))

            for boundary in boundaries:
                if abs(boundary["position"] - char_position) < 5:
                    # Found a boundary near current position
                    if word_count >= words_per_chunk * 0.7:  # At least 70% of target
                        if boundary["pause_weight"] >= 0.6:  # Strong enough boundary
                            suggested_breaks.append(i)
                            word_count = 0
                            last_strong_boundary = i
                            break

            # Force break if too long
            if word_count >= words_per_chunk * 1.3:
                # Find nearest sentence boundary
                nearest_boundary = self._find_nearest_sentence_boundary(
                    words, i, boundaries
                )
                if nearest_boundary:
                    suggested_breaks.append(nearest_boundary)
                    word_count = 0

        return suggested_breaks

    def _find_nearest_sentence_boundary(
        self,
        words: List[str],
        current_pos: int,
        boundaries: List[Dict]
    ) -> int:
        """Find nearest sentence boundary to current position."""
        char_position = len(' '.join(words[:current_pos]))

        sentence_boundaries = [
            b for b in boundaries
            if b["type"] in ["sentence_end", "paragraph_end"]
        ]

        if not sentence_boundaries:
            return current_pos

        # Find closest
        closest = min(
            sentence_boundaries,
            key=lambda b: abs(b["position"] - char_position)
        )

        # Convert back to word position
        text_to_boundary = ' '.join(words)[:closest["position"]]
        return len(text_to_boundary.split())


class VoiceDeliveryOptimizer:
    """
    Optimize content chunks for voice delivery (TTS).
    """

    def __init__(self, speaking_rate_wpm: int = 150):
        self.speaking_rate = speaking_rate_wpm
        self.prosodic_detector = ProsodicBoundaryDetector()

    def optimize_for_voice(self, chunk: str) -> Dict:
        """
        Optimize chunk for voice delivery.

        Returns:
            {
                "original": str,
                "optimized": str,
                "ssml": str,
                "estimated_duration_seconds": int,
                "readability_score": float,
                "voice_suitability_score": float
            }
        """
        # Calculate duration
        word_count = len(chunk.split())
        duration = int(word_count / self.speaking_rate * 60)

        # Generate SSML with natural pauses
        ssml = self._generate_ssml(chunk)

        # Optimize text for voice
        optimized = self._optimize_text(chunk)

        # Calculate scores
        readability = self._calculate_readability(chunk)
        voice_suitability = self._calculate_voice_suitability(chunk)

        return {
            "original": chunk,
            "optimized": optimized,
            "ssml": ssml,
            "estimated_duration_seconds": duration,
            "word_count": word_count,
            "readability_score": readability,
            "voice_suitability_score": voice_suitability
        }

    def _generate_ssml(self, text: str) -> str:
        """Generate SSML markup for TTS."""
        boundaries = self.prosodic_detector.detect_boundaries(text)

        # Insert SSML breaks at boundaries
        result = text
        offset = 0

        for boundary in boundaries:
            pos = boundary["position"] + offset
            ssml_break = boundary["ssml_break"]
            result = result[:pos] + ssml_break + result[pos:]
            offset += len(ssml_break)

        # Wrap in speak tags
        return f'<speak>{result}</speak>'

    def _optimize_text(self, text: str) -> str:
        """Optimize text for voice delivery."""
        optimized = text

        # Expand common abbreviations
        abbreviations = {
            r'\be\.g\.\s': 'for example, ',
            r'\bi\.e\.\s': 'that is, ',
            r'\betc\.': 'and so on',
            r'\bvs\.': 'versus',
            r'\bw/': 'with',
            r'\bw/o': 'without',
            r"n't\b": ' not',
        }

        for pattern, replacement in abbreviations.items():
            optimized = re.sub(pattern, replacement, optimized, flags=re.IGNORECASE)

        # Add commas for natural pauses where missing
        # Before conjunctions in long sentences
        optimized = re.sub(
            r'(\w{20,})\s+(and|but|or)\s+',
            r'\1, \2 ',
            optimized
        )

        return optimized

    def _calculate_readability(self, text: str) -> float:
        """Calculate Flesch Reading Ease score."""
        sentences = re.split(r'[.!?]+', text)
        sentences = [s.strip() for s in sentences if s.strip()]
        words = text.split()

        if not sentences or not words:
            return 0.0

        # Count syllables (simplified)
        def count_syllables(word):
            word = word.lower()
            vowels = "aeiouy"
            count = 0
            prev_was_vowel = False
            for char in word:
                is_vowel = char in vowels
                if is_vowel and not prev_was_vowel:
                    count += 1
                prev_was_vowel = is_vowel
            return max(1, count)

        total_syllables = sum(count_syllables(w) for w in words)
        avg_sentence_length = len(words) / len(sentences)
        avg_syllables_per_word = total_syllables / len(words)

        # Flesch Reading Ease formula
        score = 206.835 - (1.015 * avg_sentence_length) - (84.6 * avg_syllables_per_word)

        # Normalize to 0-1
        return max(0, min(1, score / 100))

    def _calculate_voice_suitability(self, text: str) -> float:
        """
        Calculate how suitable text is for voice delivery.

        Factors:
        - Sentence length (shorter is better for listening)
        - Complex word percentage
        - Presence of visual-only elements (tables, formulas)
        - Discourse markers for listening
        """
        score = 1.0

        # Penalize long sentences
        sentences = re.split(r'[.!?]+', text)
        avg_words_per_sentence = len(text.split()) / max(1, len(sentences))
        if avg_words_per_sentence > 25:
            score -= 0.2
        elif avg_words_per_sentence > 20:
            score -= 0.1

        # Penalize visual elements
        if re.search(r'\|.*\|.*\|', text):  # Table-like structure
            score -= 0.3
        if re.search(r'[A-Za-z]\s*=\s*[^.]+', text):  # Formulas
            score -= 0.15

        # Reward discourse markers
        discourse_markers = [
            'first', 'second', 'third', 'finally', 'next',
            'for example', 'in other words', 'to summarize',
            'importantly', 'remember', 'notice that'
        ]
        marker_count = sum(1 for m in discourse_markers if m in text.lower())
        score += min(0.2, marker_count * 0.05)

        return max(0, min(1, score))
```

### 4.2 Audio Attention Curve Optimization

Research shows listener attention follows predictable patterns.

```python
from dataclasses import dataclass
from typing import List, Dict
import numpy as np

@dataclass
class AttentionProfile:
    """Models listener attention over time."""

    # Attention curve parameters (based on research)
    INITIAL_ATTENTION: float = 0.95      # High initial engagement
    DECLINE_RATE: float = 0.03           # Per-minute decline
    FLOOR_ATTENTION: float = 0.5         # Minimum attention level
    BOOST_DECAY: float = 0.8             # Engagement boost retention

    @classmethod
    def attention_at_time(cls, seconds: int) -> float:
        """Calculate expected attention level at given time."""
        minutes = seconds / 60
        attention = cls.INITIAL_ATTENTION - (cls.DECLINE_RATE * minutes)
        return max(cls.FLOOR_ATTENTION, attention)

    @classmethod
    def optimal_chunk_duration(cls, target_attention: float = 0.8) -> int:
        """Calculate duration to maintain target attention."""
        # Solve: target = INITIAL - (DECLINE * minutes)
        minutes = (cls.INITIAL_ATTENTION - target_attention) / cls.DECLINE_RATE
        return int(minutes * 60)


class AttentionOptimizedChunker:
    """
    Chunk content to optimize listener attention.
    Places important content at high-attention points.
    """

    def __init__(
        self,
        target_attention: float = 0.8,
        engagement_boost_interval: int = 60,  # seconds
    ):
        self.target_attention = target_attention
        self.boost_interval = engagement_boost_interval
        self.max_duration = AttentionProfile.optimal_chunk_duration(target_attention)

    def optimize_chunk_structure(self, content: str) -> Dict:
        """
        Restructure content for optimal attention.

        Returns optimized structure with:
        - Hook (first 15-30 seconds)
        - Core content (middle)
        - Summary/Call-to-action (end)
        - Engagement points throughout
        """
        sentences = self._split_sentences(content)
        importance_scores = self._score_sentence_importance(sentences)

        # Identify most important sentences
        ranked = sorted(
            enumerate(importance_scores),
            key=lambda x: x[1],
            reverse=True
        )

        # Structure content
        hook_sentences = []
        core_sentences = []
        summary_sentences = []
        engagement_points = []

        # Top sentence goes to hook
        top_idx = ranked[0][0]
        hook_sentences.append(sentences[top_idx])

        # Build core with engagement points
        word_count = 0
        for i, sentence in enumerate(sentences):
            if i == top_idx:
                continue

            words = len(sentence.split())
            word_count += words

            # Check if we need an engagement point
            time_at_point = word_count / 150 * 60
            if time_at_point % self.boost_interval < 10:  # Near boost interval
                engagement_points.append({
                    "position": len(core_sentences),
                    "suggestion": self._generate_engagement_suggestion(sentence)
                })

            core_sentences.append(sentence)

        # Last important sentence to summary
        if len(ranked) > 1:
            summary_idx = ranked[1][0]
            if sentences[summary_idx] not in hook_sentences:
                summary_sentences.append(sentences[summary_idx])

        return {
            "hook": ' '.join(hook_sentences),
            "core": ' '.join(core_sentences),
            "summary": ' '.join(summary_sentences),
            "engagement_points": engagement_points,
            "structure_template": self._get_structure_template(),
            "estimated_duration": self._estimate_duration(content)
        }

    def _split_sentences(self, text: str) -> List[str]:
        """Split text into sentences."""
        sentences = re.split(r'(?<=[.!?])\s+', text)
        return [s.strip() for s in sentences if s.strip()]

    def _score_sentence_importance(self, sentences: List[str]) -> List[float]:
        """Score sentences by importance for attention optimization."""
        scores = []

        importance_markers = [
            (r'\bkey\b|\bimportant\b|\bcrucial\b|\bessential\b', 0.3),
            (r'\bremember\b|\bnote\b|\bnotice\b', 0.2),
            (r'\bfirst\b|\bprimary\b|\bmain\b', 0.2),
            (r'\bdefinition\b|\bmeaning\b|\bmeans\b', 0.25),
            (r'\bexample\b|\binstance\b|\bsuch as\b', 0.15),
        ]

        for sentence in sentences:
            score = 0.5  # Base score
            sentence_lower = sentence.lower()

            for pattern, weight in importance_markers:
                if re.search(pattern, sentence_lower):
                    score += weight

            # Boost for shorter, punchier sentences
            word_count = len(sentence.split())
            if 5 <= word_count <= 15:
                score += 0.1

            scores.append(min(1.0, score))

        return scores

    def _generate_engagement_suggestion(self, context: str) -> str:
        """Generate engagement boost suggestion."""
        suggestions = [
            "Insert rhetorical question here",
            "Add 'Let me explain why this matters...'",
            "Include brief real-world example",
            "Add transition: 'Now here's the interesting part...'",
            "Insert mini-summary of previous point"
        ]
        return np.random.choice(suggestions)

    def _get_structure_template(self) -> str:
        """Return recommended structure template."""
        return """
        OPTIMAL VOICE CHUNK STRUCTURE:

        1. HOOK (15-30 seconds)
           - Start with key insight or question
           - Establish relevance immediately

        2. CORE CONTENT (2-4 minutes)
           - Present main concepts
           - Use examples and analogies
           - Insert engagement points every 60 seconds

        3. SUMMARY (15-30 seconds)
           - Reinforce key takeaway
           - Connect to next chunk (if applicable)
        """

    def _estimate_duration(self, content: str) -> int:
        """Estimate duration in seconds."""
        words = len(content.split())
        return int(words / 150 * 60)
```

---

## 5. Content Dependency Analysis

### 5.1 Anaphora Resolution for Standalone Chunks

Chunks must be comprehensible without surrounding context.

```python
from typing import List, Dict, Tuple, Optional
import spacy
from collections import defaultdict

class AnaphoraResolver:
    """
    Resolve anaphoric references to make chunks standalone.
    Replaces pronouns and references with explicit mentions.
    """

    def __init__(self, nlp_model: str = "en_core_web_sm"):
        self.nlp = spacy.load(nlp_model)

        # Pronouns that need resolution
        self.pronouns = {
            "he", "him", "his", "she", "her", "hers",
            "it", "its", "they", "them", "their", "theirs",
            "this", "that", "these", "those",
            "which", "who", "whom"
        }

    def make_standalone(
        self,
        chunk: str,
        context: Optional[str] = None
    ) -> Dict:
        """
        Make chunk standalone by resolving references.

        Args:
            chunk: The chunk to make standalone
            context: Previous content for reference resolution

        Returns:
            {
                "original": str,
                "standalone": str,
                "resolutions": List[Dict],
                "standalone_score": float,
                "bridge_content": str  # Content to prepend if needed
            }
        """
        doc = self.nlp(chunk)

        # Find unresolved references in chunk
        unresolved = self._find_unresolved_references(doc)

        if not unresolved:
            return {
                "original": chunk,
                "standalone": chunk,
                "resolutions": [],
                "standalone_score": 1.0,
                "bridge_content": ""
            }

        # Try to resolve from context
        resolutions = []
        if context:
            context_doc = self.nlp(context)
            resolutions = self._resolve_from_context(unresolved, context_doc)

        # Apply resolutions
        standalone = self._apply_resolutions(chunk, resolutions)

        # Generate bridge content for unresolved references
        bridge = self._generate_bridge_content(unresolved, resolutions)

        # Calculate standalone score
        resolved_count = len([r for r in resolutions if r["resolved"]])
        score = resolved_count / len(unresolved) if unresolved else 1.0

        return {
            "original": chunk,
            "standalone": standalone,
            "resolutions": resolutions,
            "standalone_score": score,
            "bridge_content": bridge
        }

    def _find_unresolved_references(self, doc) -> List[Dict]:
        """Find pronouns and references that need resolution."""
        unresolved = []

        for token in doc:
            # Check for pronouns
            if token.text.lower() in self.pronouns:
                # Check if it has an antecedent in the same chunk
                has_local_antecedent = self._has_local_antecedent(token, doc)

                if not has_local_antecedent:
                    unresolved.append({
                        "text": token.text,
                        "position": token.idx,
                        "type": "pronoun",
                        "context_window": self._get_context_window(token, doc)
                    })

            # Check for demonstratives at sentence start
            if token.i == 0 or doc[token.i - 1].text in '.!?':
                if token.text.lower() in ["this", "that", "these", "those"]:
                    unresolved.append({
                        "text": token.text,
                        "position": token.idx,
                        "type": "demonstrative",
                        "context_window": self._get_context_window(token, doc)
                    })

        return unresolved

    def _has_local_antecedent(self, token, doc) -> bool:
        """Check if pronoun has antecedent within same chunk."""
        # Simple heuristic: look for noun phrases before the pronoun
        for possible_ant in doc[:token.i]:
            if possible_ant.pos_ in ["NOUN", "PROPN"]:
                # Check gender/number agreement (simplified)
                if self._agrees(token, possible_ant):
                    return True
        return False

    def _agrees(self, pronoun, noun) -> bool:
        """Check if pronoun agrees with potential antecedent."""
        # Simplified agreement check
        singular_pronouns = {"he", "him", "his", "she", "her", "hers", "it", "its"}
        plural_pronouns = {"they", "them", "their", "theirs"}

        pronoun_text = pronoun.text.lower()

        if pronoun_text in singular_pronouns:
            # Check if noun is singular (simplified)
            return not noun.text.endswith('s') or noun.text.endswith('ss')
        elif pronoun_text in plural_pronouns:
            return noun.text.endswith('s')

        return True  # Default to agreeing for demonstratives

    def _resolve_from_context(
        self,
        unresolved: List[Dict],
        context_doc
    ) -> List[Dict]:
        """Resolve references using context."""
        resolutions = []

        # Extract potential antecedents from context
        antecedents = []
        for token in context_doc:
            if token.pos_ in ["NOUN", "PROPN"]:
                antecedents.append({
                    "text": token.text,
                    "position": token.idx,
                    "noun_chunk": self._get_noun_chunk(token, context_doc)
                })

        for ref in unresolved:
            resolution = {
                "reference": ref,
                "resolved": False,
                "replacement": None
            }

            # Find best matching antecedent (most recent suitable one)
            if antecedents:
                # Use the most recent antecedent (closest to chunk)
                best_antecedent = antecedents[-1]
                resolution["resolved"] = True
                resolution["replacement"] = best_antecedent["noun_chunk"] or best_antecedent["text"]

            resolutions.append(resolution)

        return resolutions

    def _get_noun_chunk(self, token, doc) -> Optional[str]:
        """Get the full noun chunk containing token."""
        for chunk in doc.noun_chunks:
            if token in chunk:
                return chunk.text
        return None

    def _get_context_window(self, token, doc, window: int = 5) -> str:
        """Get surrounding context for a token."""
        start = max(0, token.i - window)
        end = min(len(doc), token.i + window + 1)
        return doc[start:end].text

    def _apply_resolutions(
        self,
        text: str,
        resolutions: List[Dict]
    ) -> str:
        """Apply resolutions to create standalone text."""
        result = text

        # Sort by position (reverse to maintain positions)
        sorted_resolutions = sorted(
            [r for r in resolutions if r["resolved"]],
            key=lambda r: r["reference"]["position"],
            reverse=True
        )

        for resolution in sorted_resolutions:
            ref = resolution["reference"]
            replacement = resolution["replacement"]

            # Only replace at sentence start or after certain punctuation
            pos = ref["position"]
            if pos == 0 or (pos > 0 and result[pos-1] in ' .!?,;:'):
                # Replace with: "the [replacement]" or just replacement
                if ref["type"] == "demonstrative":
                    new_text = f"the {replacement}"
                else:
                    new_text = replacement

                result = result[:pos] + new_text + result[pos + len(ref["text"]):]

        return result

    def _generate_bridge_content(
        self,
        unresolved: List[Dict],
        resolutions: List[Dict]
    ) -> str:
        """Generate bridge content for unresolved references."""
        unresolved_refs = [
            r["reference"] for r in resolutions if not r["resolved"]
        ]

        if not unresolved_refs:
            return ""

        # Generate introductory context
        bridge_parts = []
        for ref in unresolved_refs:
            if ref["type"] == "demonstrative":
                bridge_parts.append(
                    f"[Context needed: '{ref['text']}' refers to previously discussed concept]"
                )

        return ' '.join(bridge_parts)


class StandaloneChunkValidator:
    """
    Validate that chunks are standalone and comprehensible.
    """

    def __init__(self):
        self.anaphora_resolver = AnaphoraResolver()

    def validate(self, chunk: str, context: Optional[str] = None) -> Dict:
        """
        Validate chunk standalone comprehensibility.

        Returns:
            {
                "is_standalone": bool,
                "standalone_score": float,
                "issues": List[str],
                "suggested_fixes": List[str]
            }
        """
        issues = []
        fixes = []

        # Check anaphoric references
        resolution_result = self.anaphora_resolver.make_standalone(chunk, context)

        if resolution_result["standalone_score"] < 0.8:
            issues.append("Contains unresolved references")
            if resolution_result["bridge_content"]:
                fixes.append(f"Add bridge: {resolution_result['bridge_content']}")
            fixes.append("Replace pronouns with explicit references")

        # Check for incomplete definitions
        if self._has_incomplete_definitions(chunk):
            issues.append("Contains references to undefined terms")
            fixes.append("Add brief definitions for key terms")

        # Check for unexplained acronyms
        acronyms = self._find_unexplained_acronyms(chunk)
        if acronyms:
            issues.append(f"Unexplained acronyms: {', '.join(acronyms)}")
            fixes.append("Expand acronyms on first use")

        is_standalone = len(issues) == 0
        score = resolution_result["standalone_score"]

        # Adjust score for other issues
        score -= 0.1 * len([i for i in issues if "unresolved" not in i.lower()])

        return {
            "is_standalone": is_standalone,
            "standalone_score": max(0, score),
            "issues": issues,
            "suggested_fixes": fixes,
            "enhanced_chunk": resolution_result["standalone"]
        }

    def _has_incomplete_definitions(self, text: str) -> bool:
        """Check for references to undefined terms."""
        patterns = [
            r'\bthe\s+above\b',
            r'\bthe\s+following\b(?!\s*:)',
            r'\bas\s+mentioned\b',
            r'\bas\s+discussed\b',
            r'\bpreviously\b',
        ]

        for pattern in patterns:
            if re.search(pattern, text.lower()):
                return True
        return False

    def _find_unexplained_acronyms(self, text: str) -> List[str]:
        """Find acronyms that aren't explained in chunk."""
        # Find potential acronyms (2-6 uppercase letters)
        acronyms = re.findall(r'\b[A-Z]{2,6}\b', text)

        unexplained = []
        for acronym in set(acronyms):
            # Check if explained in parentheses
            explanation_pattern = rf'\([^)]*{acronym}[^)]*\)|{acronym}\s*\([^)]+\)'
            if not re.search(explanation_pattern, text):
                # Check if it's a common word in caps
                if acronym not in ["I", "A"]:
                    unexplained.append(acronym)

        return unexplained
```

---

## 6. Adaptive Chunking

### 6.1 Learner-Specific Chunk Sizing

```python
from dataclasses import dataclass
from typing import Dict, List, Optional
from enum import Enum

class ExpertiseLevel(Enum):
    NOVICE = "novice"
    INTERMEDIATE = "intermediate"
    EXPERT = "expert"

@dataclass
class LearnerProfile:
    """Learner characteristics affecting chunk optimization."""
    expertise_level: ExpertiseLevel
    cognitive_capacity_estimate: float  # 0-1 scale
    preferred_duration_seconds: int
    listening_speed_multiplier: float  # 1.0 = normal
    domain_familiarity: Dict[str, float]  # topic -> familiarity score

    @classmethod
    def default_profile(cls) -> 'LearnerProfile':
        return cls(
            expertise_level=ExpertiseLevel.INTERMEDIATE,
            cognitive_capacity_estimate=0.7,
            preferred_duration_seconds=180,
            listening_speed_multiplier=1.0,
            domain_familiarity={}
        )


class AdaptiveChunker:
    """
    Adapt chunk sizes based on learner profile and content complexity.
    """

    def __init__(self):
        self.element_analyzer = ElementInteractivityAnalyzer()
        self.objective_extractor = LearningObjectiveExtractor()

    def calculate_optimal_chunk_size(
        self,
        content: str,
        learner: LearnerProfile,
        topic: Optional[str] = None
    ) -> Dict:
        """
        Calculate optimal chunk size for specific learner and content.

        Returns:
            {
                "target_words": int,
                "target_duration_seconds": int,
                "max_concepts": int,
                "reasoning": str
            }
        """
        # Analyze content complexity
        complexity = self.element_analyzer.analyze(content)

        # Base size from learner preference
        base_duration = learner.preferred_duration_seconds

        # Adjust for expertise
        expertise_multipliers = {
            ExpertiseLevel.NOVICE: 0.7,       # Smaller chunks for novices
            ExpertiseLevel.INTERMEDIATE: 1.0,
            ExpertiseLevel.EXPERT: 1.3         # Larger chunks for experts
        }
        expertise_mult = expertise_multipliers[learner.expertise_level]

        # Adjust for content complexity
        complexity_adjustment = 1.0 - (complexity["cognitive_load_estimate"] * 0.3)

        # Adjust for domain familiarity
        familiarity_mult = 1.0
        if topic and topic in learner.domain_familiarity:
            familiarity = learner.domain_familiarity[topic]
            familiarity_mult = 0.8 + (familiarity * 0.4)  # 0.8 - 1.2 range

        # Calculate final duration
        adjusted_duration = int(
            base_duration * expertise_mult * complexity_adjustment * familiarity_mult
        )

        # Apply constraints
        adjusted_duration = max(60, min(360, adjusted_duration))

        # Calculate words (adjusted for listening speed)
        words_per_minute = 150 * learner.listening_speed_multiplier
        target_words = int(adjusted_duration / 60 * words_per_minute)

        # Calculate max concepts
        base_concepts = 4
        if learner.expertise_level == ExpertiseLevel.EXPERT:
            base_concepts = 6
        elif learner.expertise_level == ExpertiseLevel.NOVICE:
            base_concepts = 3

        max_concepts = int(base_concepts * learner.cognitive_capacity_estimate)

        reasoning = (
            f"Expertise: {learner.expertise_level.value} (x{expertise_mult:.1f}), "
            f"Complexity: {complexity['cognitive_load_estimate']:.2f} (x{complexity_adjustment:.2f}), "
            f"Familiarity: {familiarity_mult:.2f}"
        )

        return {
            "target_words": target_words,
            "target_duration_seconds": adjusted_duration,
            "max_concepts": max_concepts,
            "reasoning": reasoning,
            "complexity_analysis": complexity
        }

    def adaptive_chunk(
        self,
        content: str,
        learner: LearnerProfile,
        topic: Optional[str] = None
    ) -> List[Dict]:
        """
        Chunk content adaptively based on learner profile.
        """
        # Get optimal parameters
        params = self.calculate_optimal_chunk_size(content, learner, topic)

        # Use semantic chunker with adaptive parameters
        chunker = SemanticMicroChunker(
            target_chunk_words=params["target_words"],
            max_chunk_sentences=params["target_words"] // 15  # ~15 words/sentence
        )

        chunks = chunker.chunk(content)

        # Validate and adjust chunks
        validated_chunks = []
        for chunk in chunks:
            # Check concept count
            complexity = self.element_analyzer.analyze(chunk.content)

            if complexity["unique_concepts"] > params["max_concepts"]:
                # Split further
                sub_chunks = self._split_by_concepts(
                    chunk.content,
                    params["max_concepts"]
                )
                validated_chunks.extend(sub_chunks)
            else:
                validated_chunks.append({
                    "content": chunk.content,
                    "coherence_score": chunk.coherence_score,
                    "concept_count": complexity["unique_concepts"],
                    "estimated_duration": params["target_duration_seconds"]
                })

        return validated_chunks

    def _split_by_concepts(
        self,
        content: str,
        max_concepts: int
    ) -> List[Dict]:
        """Split content to ensure max concepts per chunk."""
        sentences = re.split(r'(?<=[.!?])\s+', content)

        chunks = []
        current_sentences = []

        for sentence in sentences:
            test_content = ' '.join(current_sentences + [sentence])
            complexity = self.element_analyzer.analyze(test_content)

            if complexity["unique_concepts"] > max_concepts and current_sentences:
                # Save current chunk
                chunks.append({
                    "content": ' '.join(current_sentences),
                    "coherence_score": 0.8,  # Estimated
                    "concept_count": max_concepts
                })
                current_sentences = [sentence]
            else:
                current_sentences.append(sentence)

        # Add remaining
        if current_sentences:
            chunks.append({
                "content": ' '.join(current_sentences),
                "coherence_score": 0.8,
                "concept_count": self.element_analyzer.analyze(
                    ' '.join(current_sentences)
                )["unique_concepts"]
            })

        return chunks
```

---

## 7. Quality Metrics

### 7.1 Comprehensive Chunk Quality Assessment

```python
from dataclasses import dataclass, field
from typing import List, Dict, Optional
import numpy as np

@dataclass
class ChunkQualityMetrics:
    """Comprehensive quality metrics for a content chunk."""

    # Coherence metrics
    semantic_coherence: float = 0.0       # Internal topic consistency
    local_coherence: float = 0.0          # Adjacent sentence flow
    global_coherence: float = 0.0         # Overall narrative structure

    # Standalone metrics
    standalone_score: float = 0.0         # Comprehensible without context
    reference_resolution: float = 0.0      # Anaphora properly resolved

    # Voice suitability
    voice_suitability: float = 0.0        # Good for TTS
    prosodic_naturalness: float = 0.0     # Natural pause points
    listening_difficulty: float = 0.0      # Cognitive load for listeners

    # Learning effectiveness
    objective_clarity: float = 0.0        # Single clear learning objective
    concept_density: float = 0.0          # Appropriate information density
    bloom_level_consistency: float = 0.0  # Consistent cognitive level

    # Technical quality
    readability_score: float = 0.0        # Flesch Reading Ease
    sentence_length_variance: float = 0.0  # Variety in sentence length
    word_complexity: float = 0.0          # Average word difficulty

    # Overall
    overall_quality: float = 0.0

    def calculate_overall(self, weights: Optional[Dict[str, float]] = None):
        """Calculate weighted overall quality score."""
        default_weights = {
            "semantic_coherence": 0.15,
            "standalone_score": 0.15,
            "voice_suitability": 0.15,
            "objective_clarity": 0.15,
            "concept_density": 0.10,
            "readability_score": 0.10,
            "prosodic_naturalness": 0.10,
            "local_coherence": 0.10,
        }

        weights = weights or default_weights

        self.overall_quality = sum(
            getattr(self, metric) * weight
            for metric, weight in weights.items()
            if hasattr(self, metric)
        )

        return self.overall_quality


class ChunkQualityAnalyzer:
    """
    Comprehensive quality analysis for microlearning chunks.
    """

    def __init__(self):
        self.element_analyzer = ElementInteractivityAnalyzer()
        self.objective_extractor = LearningObjectiveExtractor()
        self.voice_optimizer = VoiceDeliveryOptimizer()
        self.standalone_validator = StandaloneChunkValidator()
        self.prosodic_detector = ProsodicBoundaryDetector()

    def analyze(
        self,
        chunk: str,
        context: Optional[str] = None
    ) -> ChunkQualityMetrics:
        """
        Perform comprehensive quality analysis on a chunk.
        """
        metrics = ChunkQualityMetrics()

        # Coherence analysis
        metrics.semantic_coherence = self._analyze_semantic_coherence(chunk)
        metrics.local_coherence = self._analyze_local_coherence(chunk)

        # Standalone analysis
        standalone_result = self.standalone_validator.validate(chunk, context)
        metrics.standalone_score = standalone_result["standalone_score"]
        metrics.reference_resolution = standalone_result["standalone_score"]

        # Voice suitability
        voice_result = self.voice_optimizer.optimize_for_voice(chunk)
        metrics.voice_suitability = voice_result["voice_suitability_score"]
        metrics.prosodic_naturalness = self._analyze_prosodic_quality(chunk)
        metrics.listening_difficulty = 1 - self._estimate_listening_difficulty(chunk)

        # Learning effectiveness
        objective = self.objective_extractor.extract_objective(chunk)
        metrics.objective_clarity = objective["confidence"]

        complexity = self.element_analyzer.analyze(chunk)
        metrics.concept_density = self._score_concept_density(complexity)

        # Technical quality
        metrics.readability_score = voice_result["readability_score"]
        metrics.sentence_length_variance = self._analyze_sentence_variety(chunk)
        metrics.word_complexity = self._analyze_word_complexity(chunk)

        # Calculate overall
        metrics.calculate_overall()

        return metrics

    def _analyze_semantic_coherence(self, text: str) -> float:
        """Analyze semantic coherence using sentence embeddings."""
        # Simplified - in production, use sentence-transformers
        sentences = re.split(r'(?<=[.!?])\s+', text)

        if len(sentences) < 2:
            return 1.0

        # Use lexical overlap as proxy for coherence
        all_words = set()
        sentence_words = []

        for sentence in sentences:
            words = set(re.findall(r'\b\w{4,}\b', sentence.lower()))
            sentence_words.append(words)
            all_words.update(words)

        if not all_words:
            return 0.5

        # Calculate average overlap between adjacent sentences
        overlaps = []
        for i in range(len(sentence_words) - 1):
            overlap = len(sentence_words[i] & sentence_words[i+1])
            max_possible = min(len(sentence_words[i]), len(sentence_words[i+1]))
            if max_possible > 0:
                overlaps.append(overlap / max_possible)

        return np.mean(overlaps) if overlaps else 0.5

    def _analyze_local_coherence(self, text: str) -> float:
        """Analyze local coherence through discourse markers."""
        discourse_markers = [
            'therefore', 'however', 'furthermore', 'moreover',
            'consequently', 'additionally', 'thus', 'hence',
            'for example', 'in contrast', 'similarly', 'specifically',
            'first', 'second', 'finally', 'next', 'then'
        ]

        text_lower = text.lower()
        marker_count = sum(1 for m in discourse_markers if m in text_lower)

        sentences = re.split(r'(?<=[.!?])\s+', text)
        expected_markers = max(1, len(sentences) // 3)

        score = min(1.0, marker_count / expected_markers)
        return score

    def _analyze_prosodic_quality(self, text: str) -> float:
        """Analyze quality of prosodic structure."""
        boundaries = self.prosodic_detector.detect_boundaries(text)

        # Check distribution of pause points
        sentence_count = len(re.split(r'(?<=[.!?])\s+', text))

        if sentence_count == 0:
            return 0.5

        # Good prosodic structure has regular pause distribution
        pause_weights = [b["pause_weight"] for b in boundaries]

        if not pause_weights:
            return 0.5

        # Calculate variance - lower variance = more regular pacing
        variance = np.var(pause_weights)
        score = 1 - min(1, variance)

        return score

    def _estimate_listening_difficulty(self, text: str) -> float:
        """Estimate cognitive load for listening."""
        # Factors that increase listening difficulty
        difficulty = 0.0

        # Long sentences
        sentences = re.split(r'(?<=[.!?])\s+', text)
        avg_words = np.mean([len(s.split()) for s in sentences if s])
        if avg_words > 25:
            difficulty += 0.3
        elif avg_words > 20:
            difficulty += 0.15

        # Complex words (polysyllabic)
        words = text.split()
        complex_words = sum(1 for w in words if len(re.findall(r'[aeiouy]', w.lower())) > 3)
        if complex_words / len(words) > 0.3:
            difficulty += 0.2

        # Nested clauses
        if text.count(',') > len(sentences) * 2:
            difficulty += 0.15

        # Technical density
        complexity = self.element_analyzer.analyze(text)
        difficulty += complexity["cognitive_load_estimate"] * 0.3

        return min(1.0, difficulty)

    def _score_concept_density(self, complexity: Dict) -> float:
        """Score concept density (should be moderate)."""
        concepts = complexity["unique_concepts"]

        # Optimal: 3-5 concepts per chunk
        if 3 <= concepts <= 5:
            return 1.0
        elif 2 <= concepts <= 6:
            return 0.8
        elif concepts < 2:
            return 0.6  # Too sparse
        else:
            return max(0.3, 1 - (concepts - 6) * 0.1)  # Too dense

    def _analyze_sentence_variety(self, text: str) -> float:
        """Analyze variety in sentence structure."""
        sentences = re.split(r'(?<=[.!?])\s+', text)

        if len(sentences) < 2:
            return 1.0

        lengths = [len(s.split()) for s in sentences if s]

        # Good variety: coefficient of variation around 0.3-0.5
        if not lengths:
            return 0.5

        cv = np.std(lengths) / np.mean(lengths) if np.mean(lengths) > 0 else 0

        if 0.25 <= cv <= 0.55:
            return 1.0
        elif cv < 0.25:
            return 0.7  # Too uniform
        else:
            return max(0.5, 1 - (cv - 0.55))  # Too varied

    def _analyze_word_complexity(self, text: str) -> float:
        """Analyze word complexity level."""
        words = re.findall(r'\b\w+\b', text.lower())

        if not words:
            return 0.5

        # Average word length
        avg_length = np.mean([len(w) for w in words])

        # Optimal average: 5-7 characters
        if 5 <= avg_length <= 7:
            return 1.0
        elif 4 <= avg_length <= 8:
            return 0.8
        else:
            return 0.6

    def generate_quality_report(
        self,
        chunks: List[str],
        context: Optional[str] = None
    ) -> Dict:
        """Generate comprehensive quality report for multiple chunks."""
        all_metrics = []

        for i, chunk in enumerate(chunks):
            chunk_context = chunks[i-1] if i > 0 else context
            metrics = self.analyze(chunk, chunk_context)
            all_metrics.append(metrics)

        # Aggregate statistics
        return {
            "chunk_count": len(chunks),
            "average_quality": np.mean([m.overall_quality for m in all_metrics]),
            "min_quality": min(m.overall_quality for m in all_metrics),
            "max_quality": max(m.overall_quality for m in all_metrics),
            "quality_std": np.std([m.overall_quality for m in all_metrics]),
            "metrics_by_chunk": [
                {
                    "chunk_index": i,
                    "overall": m.overall_quality,
                    "coherence": m.semantic_coherence,
                    "standalone": m.standalone_score,
                    "voice": m.voice_suitability,
                    "objective": m.objective_clarity
                }
                for i, m in enumerate(all_metrics)
            ],
            "recommendations": self._generate_recommendations(all_metrics)
        }

    def _generate_recommendations(
        self,
        metrics: List[ChunkQualityMetrics]
    ) -> List[str]:
        """Generate improvement recommendations."""
        recommendations = []

        avg_coherence = np.mean([m.semantic_coherence for m in metrics])
        if avg_coherence < 0.7:
            recommendations.append(
                "Improve semantic coherence: ensure each chunk focuses on related concepts"
            )

        avg_standalone = np.mean([m.standalone_score for m in metrics])
        if avg_standalone < 0.8:
            recommendations.append(
                "Improve standalone comprehensibility: resolve pronouns and add context"
            )

        avg_voice = np.mean([m.voice_suitability for m in metrics])
        if avg_voice < 0.7:
            recommendations.append(
                "Optimize for voice: shorten sentences, add discourse markers"
            )

        avg_objective = np.mean([m.objective_clarity for m in metrics])
        if avg_objective < 0.7:
            recommendations.append(
                "Clarify learning objectives: each chunk should address one clear objective"
            )

        return recommendations
```

---

## 8. Integration with SARAG Components

### 8.1 Complete Chunking Pipeline

```python
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple
from enum import Enum
import hashlib

@dataclass
class MicrolearningChunk:
    """A fully processed microlearning chunk ready for voice delivery."""

    id: str
    content: str
    standalone_content: str
    ssml_content: str

    # Metadata
    source_document: str
    chunk_index: int

    # Learning design
    learning_objective: Dict
    bloom_level: str
    concept_count: int
    prerequisites: List[str]

    # Voice delivery
    estimated_duration_seconds: int
    word_count: int
    speaking_rate_adjustment: float

    # Quality metrics
    quality_metrics: ChunkQualityMetrics

    # Integration
    related_questions: List[str]  # Links to question bank
    related_explanations: List[str]  # Links to explanation variants


class MicrolearningChunkingPipeline:
    """
    Complete pipeline for chunking educational content into
    voice-deliverable microlearning units.
    """

    def __init__(
        self,
        embedding_model: str = "all-MiniLM-L6-v2",
        default_learner_profile: Optional[LearnerProfile] = None
    ):
        # Initialize components
        self.semantic_chunker = SemanticMicroChunker(model_name=embedding_model)
        self.texttiling_chunker = TextTilingChunker()
        self.element_analyzer = ElementInteractivityAnalyzer()
        self.objective_extractor = LearningObjectiveExtractor()
        self.anaphora_resolver = AnaphoraResolver()
        self.voice_optimizer = VoiceDeliveryOptimizer()
        self.prosodic_detector = ProsodicBoundaryDetector()
        self.quality_analyzer = ChunkQualityAnalyzer()
        self.adaptive_chunker = AdaptiveChunker()

        self.default_learner = default_learner_profile or LearnerProfile.default_profile()

    def process_document(
        self,
        document_text: str,
        document_id: str,
        learner_profile: Optional[LearnerProfile] = None,
        topic: Optional[str] = None
    ) -> List[MicrolearningChunk]:
        """
        Process a document into microlearning chunks.

        Args:
            document_text: Full document content
            document_id: Unique identifier for source document
            learner_profile: Target learner characteristics
            topic: Document topic for domain-specific optimization

        Returns:
            List of fully processed MicrolearningChunk objects
        """
        learner = learner_profile or self.default_learner

        # Step 1: Initial segmentation
        raw_chunks = self._initial_segmentation(document_text, learner, topic)

        # Step 2: Validate and refine chunks
        refined_chunks = self._refine_chunks(raw_chunks, learner)

        # Step 3: Make chunks standalone
        standalone_chunks = self._make_standalone(refined_chunks, document_text)

        # Step 4: Optimize for voice delivery
        voice_chunks = self._optimize_for_voice(standalone_chunks)

        # Step 5: Extract learning objectives and metadata
        enriched_chunks = self._enrich_with_metadata(voice_chunks)

        # Step 6: Quality assessment
        assessed_chunks = self._assess_quality(enriched_chunks)

        # Step 7: Build final MicrolearningChunk objects
        final_chunks = self._build_final_chunks(
            assessed_chunks, document_id
        )

        return final_chunks

    def _initial_segmentation(
        self,
        text: str,
        learner: LearnerProfile,
        topic: Optional[str]
    ) -> List[Dict]:
        """Perform initial content segmentation."""
        # Get adaptive parameters
        params = self.adaptive_chunker.calculate_optimal_chunk_size(
            text, learner, topic
        )

        # Use hybrid approach: semantic + texttiling
        semantic_chunks = self.semantic_chunker.chunk(text)

        # Convert to dict format
        raw_chunks = []
        for i, chunk in enumerate(semantic_chunks):
            raw_chunks.append({
                "content": chunk.content,
                "index": i,
                "coherence": chunk.coherence_score,
                "target_params": params
            })

        return raw_chunks

    def _refine_chunks(
        self,
        chunks: List[Dict],
        learner: LearnerProfile
    ) -> List[Dict]:
        """Refine chunks based on cognitive constraints."""
        refined = []

        for chunk in chunks:
            content = chunk["content"]
            params = chunk["target_params"]

            # Check element interactivity
            complexity = self.element_analyzer.analyze(content)

            # If too complex, split further
            if complexity["unique_concepts"] > params["max_concepts"]:
                sub_chunks = self._split_by_objective(content, params["max_concepts"])
                for j, sub in enumerate(sub_chunks):
                    refined.append({
                        **chunk,
                        "content": sub,
                        "sub_index": j,
                        "complexity": self.element_analyzer.analyze(sub)
                    })
            else:
                refined.append({
                    **chunk,
                    "complexity": complexity
                })

        return refined

    def _split_by_objective(
        self,
        content: str,
        max_concepts: int
    ) -> List[str]:
        """Split content to ensure single objective per chunk."""
        sentences = re.split(r'(?<=[.!?])\s+', content)

        chunks = []
        current = []

        for sentence in sentences:
            test_content = ' '.join(current + [sentence])

            # Check if adding sentence changes objective
            if current:
                current_obj = self.objective_extractor.extract_objective(
                    ' '.join(current)
                )
                new_obj = self.objective_extractor.extract_objective(test_content)

                if (new_obj["bloom_level"] != current_obj["bloom_level"] and
                    len(current) >= 3):
                    chunks.append(' '.join(current))
                    current = [sentence]
                    continue

            # Check concept count
            complexity = self.element_analyzer.analyze(test_content)
            if complexity["unique_concepts"] > max_concepts and len(current) >= 3:
                chunks.append(' '.join(current))
                current = [sentence]
            else:
                current.append(sentence)

        if current:
            chunks.append(' '.join(current))

        return chunks

    def _make_standalone(
        self,
        chunks: List[Dict],
        full_document: str
    ) -> List[Dict]:
        """Make each chunk standalone and comprehensible."""
        standalone_chunks = []

        for i, chunk in enumerate(chunks):
            # Get context from previous chunks
            context = None
            if i > 0:
                context = chunks[i-1]["content"]

            # Resolve references
            result = self.anaphora_resolver.make_standalone(
                chunk["content"], context
            )

            standalone_chunks.append({
                **chunk,
                "standalone_content": result["standalone"],
                "bridge_content": result["bridge_content"],
                "standalone_score": result["standalone_score"]
            })

        return standalone_chunks

    def _optimize_for_voice(self, chunks: List[Dict]) -> List[Dict]:
        """Optimize chunks for voice delivery."""
        optimized = []

        for chunk in chunks:
            voice_result = self.voice_optimizer.optimize_for_voice(
                chunk["standalone_content"]
            )

            optimized.append({
                **chunk,
                "voice_optimized": voice_result["optimized"],
                "ssml": voice_result["ssml"],
                "duration_seconds": voice_result["estimated_duration_seconds"],
                "word_count": voice_result["word_count"],
                "voice_suitability": voice_result["voice_suitability_score"]
            })

        return optimized

    def _enrich_with_metadata(self, chunks: List[Dict]) -> List[Dict]:
        """Add learning objectives and metadata."""
        enriched = []

        for chunk in chunks:
            # Extract learning objective
            objective = self.objective_extractor.extract_objective(
                chunk["voice_optimized"]
            )

            # Validate single objective
            is_valid, message = self.objective_extractor.validate_single_objective(
                chunk["voice_optimized"]
            )

            enriched.append({
                **chunk,
                "learning_objective": objective,
                "objective_valid": is_valid,
                "objective_message": message
            })

        return enriched

    def _assess_quality(self, chunks: List[Dict]) -> List[Dict]:
        """Assess quality of each chunk."""
        assessed = []

        for i, chunk in enumerate(chunks):
            context = chunks[i-1]["content"] if i > 0 else None

            metrics = self.quality_analyzer.analyze(
                chunk["voice_optimized"],
                context
            )

            assessed.append({
                **chunk,
                "quality_metrics": metrics
            })

        return assessed

    def _build_final_chunks(
        self,
        chunks: List[Dict],
        document_id: str
    ) -> List[MicrolearningChunk]:
        """Build final MicrolearningChunk objects."""
        final = []

        for i, chunk in enumerate(chunks):
            chunk_id = self._generate_chunk_id(document_id, i, chunk["content"])

            final.append(MicrolearningChunk(
                id=chunk_id,
                content=chunk["content"],
                standalone_content=chunk["standalone_content"],
                ssml_content=chunk["ssml"],
                source_document=document_id,
                chunk_index=i,
                learning_objective=chunk["learning_objective"],
                bloom_level=chunk["learning_objective"]["bloom_level"],
                concept_count=chunk["complexity"]["unique_concepts"],
                prerequisites=[],  # To be filled by curriculum sequencing
                estimated_duration_seconds=chunk["duration_seconds"],
                word_count=chunk["word_count"],
                speaking_rate_adjustment=1.0,
                quality_metrics=chunk["quality_metrics"],
                related_questions=[],  # To be filled by question generation
                related_explanations=[]  # To be filled by explanation generation
            ))

        return final

    def _generate_chunk_id(
        self,
        document_id: str,
        index: int,
        content: str
    ) -> str:
        """Generate unique chunk identifier."""
        hash_input = f"{document_id}:{index}:{content[:100]}"
        return f"chunk_{hashlib.md5(hash_input.encode()).hexdigest()[:12]}"
```

### 8.2 Database Schema

```python
"""
Database schema for microlearning chunks.
Compatible with the existing SARAG knowledge graph structure.
"""

CHUNK_SCHEMA = {
    "chunks": {
        "id": "VARCHAR(50) PRIMARY KEY",
        "source_document_id": "VARCHAR(50) NOT NULL",
        "chunk_index": "INTEGER NOT NULL",
        "content": "TEXT NOT NULL",
        "standalone_content": "TEXT NOT NULL",
        "ssml_content": "TEXT",

        # Learning metadata
        "learning_objective_text": "TEXT",
        "bloom_level": "VARCHAR(20)",
        "concept_count": "INTEGER",

        # Voice delivery
        "estimated_duration_seconds": "INTEGER",
        "word_count": "INTEGER",
        "speaking_rate_adjustment": "FLOAT DEFAULT 1.0",

        # Quality scores
        "overall_quality": "FLOAT",
        "coherence_score": "FLOAT",
        "standalone_score": "FLOAT",
        "voice_suitability_score": "FLOAT",

        # Timestamps
        "created_at": "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
        "updated_at": "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",

        # Indexes
        "_indexes": [
            "CREATE INDEX idx_chunk_document ON chunks(source_document_id)",
            "CREATE INDEX idx_chunk_bloom ON chunks(bloom_level)",
            "CREATE INDEX idx_chunk_quality ON chunks(overall_quality)",
        ]
    },

    "chunk_concepts": {
        "id": "SERIAL PRIMARY KEY",
        "chunk_id": "VARCHAR(50) REFERENCES chunks(id)",
        "concept_id": "VARCHAR(50) REFERENCES concepts(id)",
        "relevance_score": "FLOAT",

        "_indexes": [
            "CREATE INDEX idx_chunk_concept ON chunk_concepts(chunk_id, concept_id)",
        ]
    },

    "chunk_prerequisites": {
        "id": "SERIAL PRIMARY KEY",
        "chunk_id": "VARCHAR(50) REFERENCES chunks(id)",
        "prerequisite_chunk_id": "VARCHAR(50) REFERENCES chunks(id)",
        "dependency_type": "VARCHAR(20)",  # 'hard', 'soft', 'optional'

        "_indexes": [
            "CREATE INDEX idx_chunk_prereq ON chunk_prerequisites(chunk_id)",
        ]
    },

    "chunk_questions": {
        "id": "SERIAL PRIMARY KEY",
        "chunk_id": "VARCHAR(50) REFERENCES chunks(id)",
        "question_id": "VARCHAR(50) REFERENCES questions(id)",
        "question_type": "VARCHAR(20)",  # 'comprehension', 'application', 'retrieval'
        "placement": "VARCHAR(20)",  # 'before', 'during', 'after'
    },

    "chunk_delivery_stats": {
        "id": "SERIAL PRIMARY KEY",
        "chunk_id": "VARCHAR(50) REFERENCES chunks(id)",
        "learner_id": "VARCHAR(50)",
        "completion_rate": "FLOAT",
        "comprehension_score": "FLOAT",
        "playback_speed": "FLOAT",
        "replay_count": "INTEGER",
        "timestamp": "TIMESTAMP DEFAULT CURRENT_TIMESTAMP",
    }
}
```

---

## 9. Best Practices Summary

### 9.1 Chunking Guidelines

| Aspect | Guideline | Rationale |
|--------|-----------|-----------|
| Duration | 3-5 minutes | Optimal attention and engagement |
| Word count | 450-750 words | At 150 wpm speaking rate |
| Concepts | 3-5 per chunk | Cowan's working memory limit |
| Objective | Single per chunk | Clear learning focus |
| Sentences | 5-15 per chunk | Adequate development |
| Coherence | >0.7 score | Topical consistency |

### 9.2 Voice-Specific Optimizations

1. **Sentence length**: Keep average under 20 words
2. **Discourse markers**: Include transitions every 2-3 sentences
3. **Abbreviations**: Expand all abbreviations
4. **Numbers**: Spell out or provide context
5. **Lists**: Convert to flowing prose or signal explicitly
6. **Pauses**: Insert SSML breaks at natural boundaries

### 9.3 Quality Thresholds

| Metric | Minimum | Target | Excellent |
|--------|---------|--------|-----------|
| Overall quality | 0.6 | 0.75 | 0.85+ |
| Coherence | 0.6 | 0.7 | 0.8+ |
| Standalone | 0.7 | 0.85 | 0.95+ |
| Voice suitability | 0.6 | 0.75 | 0.85+ |
| Objective clarity | 0.5 | 0.7 | 0.9+ |

---

## 10. References

### Cognitive Load Theory
- [Cowan (2001) - The Magical Number 4 in Short-Term Memory](https://pubmed.ncbi.nlm.nih.gov/11515286/)
- [Paas & Sweller (2020) - Cognitive Load Theory: Methods to Manage Working Memory](https://journals.sagepub.com/doi/10.1177/0963721420922183)
- [Element Interactivity and Cognitive Load](https://link.springer.com/article/10.1007/s10648-023-09782-w)

### Text Segmentation
- [TextTiling - Hearst (1997)](https://aclanthology.org/J97-1003.pdf)
- [TopicTiling - LDA-based Segmentation](https://aclanthology.org/W12-3307.pdf)
- [Sentence Transformers Documentation](https://sbert.net/)
- [BERTopic Documentation](https://maartengr.github.io/BERTopic/)

### Microlearning Research
- [Microlearning Systematic Review (2024)](https://www.sciencedirect.com/science/article/pii/S2405844024174440)
- [Video Engagement Research - edX](https://up.csail.mit.edu/other-pubs/las2014-pguo-engagement.pdf)
- [Spaced Repetition Integration](https://en.wikipedia.org/wiki/Spaced_repetition)

### Voice and Audio Learning
- [Prosodic Boundaries Detection](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0250969)
- [PauseSpeech - Pause-based Prosody Modeling](https://arxiv.org/abs/2306.07489)
- [Listening Effort Research](https://pubmed.ncbi.nlm.nih.gov/38440900/)

### Coherence and Quality
- [TAACO - Text Cohesion Analysis](https://link.springer.com/article/10.3758/s13428-015-0651-7)
- [Coh-Metrix](https://soletlab.asu.edu/coh-metrix/)
- [Flesch-Kincaid Readability](https://en.wikipedia.org/wiki/Flesch%E2%80%93Kincaid_readability_tests)

### Adaptive Learning
- [Deep Knowledge Tracing and Cognitive Load Estimation](https://pmc.ncbi.nlm.nih.gov/articles/PMC12246154/)
- [Adaptive Microlearning Systems](https://www.nature.com/articles/s41598-024-77122-1)

### NLP Tools
- [LangChain Text Splitters](https://docs.langchain.com/oss/python/integrations/splitters)
- [Anaphora and Coreference Resolution](https://www.sciencedirect.com/science/article/abs/pii/S1566253519303677)
- [RST Discourse Parsing](https://www.sciencedirect.com/science/article/abs/pii/S0957417420302451)
