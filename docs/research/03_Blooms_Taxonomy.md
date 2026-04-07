# Bloom's Taxonomy Research Documentation

## Overview

Bloom's Taxonomy is a hierarchical classification system for educational learning objectives. It provides a framework for categorizing cognitive skills from simple recall to complex creation, essential for structuring pedagogically-valid curricula.

## Historical Background

- **Original**: Benjamin Bloom et al. (1956) - Knowledge, Comprehension, Application, Analysis, Synthesis, Evaluation
- **Revised**: Anderson & Krathwohl (2001) - Remember, Understand, Apply, Analyze, Evaluate, Create
- **Change**: Nouns → Verbs (emphasizing cognitive processes)

## The Six Cognitive Levels (Revised)

### Level 1: Remember (Low-Order)
**Definition**: Retrieve, recall, or recognize relevant knowledge from long-term memory.

**Action Verbs**:
- cite, define, describe, identify, label, list
- match, name, outline, quote, recall, report
- reproduce, retrieve, show, state, tabulate, tell

**Concept Indicators** (for NLP detection):
- Definitions, facts, lists, terminology
- "What is...", "Name the...", "List the..."

### Level 2: Understand (Low-Order)
**Definition**: Construct meaning from instructional messages through interpreting, exemplifying, classifying, summarizing, inferring, comparing, and explaining.

**Action Verbs**:
- classify, compare, contrast, demonstrate, describe
- discuss, distinguish, explain, extend, illustrate
- infer, interpret, outline, paraphrase, predict
- reiterate, rewrite, show, summarize, translate

**Concept Indicators**:
- Explanations, examples, comparisons
- "Explain why...", "Compare...", "What does X mean..."

### Level 3: Apply (Low-Order)
**Definition**: Carry out or use a procedure in a given situation.

**Action Verbs**:
- apply, calculate, carry out, change, classify
- complete, compute, demonstrate, discover, dramatize
- employ, examine, execute, experiment, illustrate
- implement, interpret, manipulate, modify, operate
- practice, predict, prepare, produce, relate
- schedule, show, sketch, solve, use, write

**Concept Indicators**:
- Procedures, methods, techniques, algorithms
- "How would you use...", "Calculate...", "Apply..."

### Level 4: Analyze (High-Order)
**Definition**: Break material into constituent parts and determine how parts relate to one another and to an overall structure or purpose.

**Action Verbs**:
- analyze, arrange, break down, categorize, classify
- compare, connect, contrast, deconstruct, detect
- diagram, differentiate, discriminate, distinguish
- divide, explain, identify, integrate, inventory
- order, organize, relate, separate

**Concept Indicators**:
- Relationships, components, structures
- "What are the parts of...", "How does X relate to Y..."

### Level 5: Evaluate (High-Order)
**Definition**: Make judgments based on criteria and standards.

**Action Verbs**:
- appraise, argue, assess, choose, compare
- conclude, consider, contrast, convince, criticize
- critique, decide, defend, determine, discriminate
- evaluate, grade, interpret, judge, justify
- measure, prioritize, rank, rate, recommend
- select, support, test, validate, value, verify

**Concept Indicators**:
- Criteria, standards, judgments
- "Is X better than Y...", "What criteria...", "Evaluate..."

### Level 6: Create (High-Order)
**Definition**: Put elements together to form a coherent or functional whole; reorganize elements into a new pattern or structure.

**Action Verbs**:
- arrange, assemble, build, categorize, collect
- combine, compile, compose, construct, create
- design, develop, devise, explain, formulate
- generate, integrate, invent, make, manage
- modify, organize, perform, plan, prepare
- produce, propose, rearrange, reconstruct
- reorganize, revise, rewrite, set up, synthesize, write

**Concept Indicators**:
- Novel creations, designs, syntheses
- "Design a...", "Create...", "Develop..."

## Automatic Classification Approaches

### Machine Learning Methods

From EDM 2022 research on automatic Bloom's classification:

**Dataset**: 21,380 learning objectives from 5,558 courses at Australian university

**Methods Tested**:
1. Naive Bayes
2. Logistic Regression
3. Support Vector Machine (SVM)
4. Random Forest
5. XGBoost
6. BERT-based classifiers

**Features Used**:
- TF-IDF of action verbs
- Word2Vec embeddings
- Sentence-level BERT embeddings
- N-grams around verbs

### NLP Classification Pipeline

```python
class BloomClassifier:
    def __init__(self):
        self.level_verbs = {
            1: {"define", "list", "name", "recall", "identify", ...},
            2: {"explain", "describe", "compare", "summarize", ...},
            3: {"apply", "use", "implement", "execute", "solve", ...},
            4: {"analyze", "differentiate", "examine", "compare", ...},
            5: {"evaluate", "assess", "judge", "critique", "justify", ...},
            6: {"create", "design", "develop", "construct", "synthesize", ...}
        }
        self.bert_model = load_bert_classifier()

    def classify_concept(self, concept_text: str) -> int:
        """Classify concept into Bloom's level (1-6)."""

        # Rule-based: check for action verbs
        tokens = word_tokenize(concept_text.lower())
        for level, verbs in self.level_verbs.items():
            if any(token in verbs for token in tokens):
                return level

        # ML-based: use BERT classifier
        return self.bert_model.predict(concept_text)

    def classify_with_confidence(self, text: str) -> Tuple[int, float]:
        """Return Bloom level with confidence score."""
        probabilities = self.bert_model.predict_proba(text)
        level = np.argmax(probabilities) + 1
        confidence = probabilities[level - 1]
        return level, confidence
```

### Feature Engineering for Bloom Classification

```python
def extract_bloom_features(text: str) -> Dict[str, Any]:
    """Extract features indicative of Bloom's level."""

    # Parse text
    doc = nlp(text)

    features = {
        # Verb-based features
        "has_action_verb": any(token.pos_ == "VERB" for token in doc),
        "verb_lemmas": [t.lemma_ for t in doc if t.pos_ == "VERB"],

        # Complexity indicators
        "sentence_length": len(doc),
        "avg_word_length": np.mean([len(t.text) for t in doc]),
        "has_comparison": any(t.lemma_ in ["compare", "contrast"] for t in doc),
        "has_evaluation": any(t.lemma_ in ["evaluate", "assess", "judge"] for t in doc),
        "has_creation": any(t.lemma_ in ["create", "design", "develop"] for t in doc),

        # Structural indicators
        "has_question_word": text.lower().startswith(("what", "how", "why", "when")),
        "has_conditional": "if" in text.lower(),

        # Domain complexity (for technical content)
        "technical_term_ratio": count_technical_terms(doc) / len(doc),
    }

    return features
```

## Application to PCVM

### Concept Extraction with Bloom Level

```python
class BloomAwareConceptExtractor:
    """Extract concepts and assign Bloom's Taxonomy levels."""

    def __init__(self, llm_client, bloom_classifier):
        self.llm = llm_client
        self.classifier = bloom_classifier

    async def extract_concepts(self, chunk: str) -> List[ConceptWithBloom]:
        """Extract concepts with Bloom level annotation."""

        # LLM extraction
        concepts = await self.llm.extract_concepts(chunk)

        # Classify each concept
        results = []
        for concept in concepts:
            level, confidence = self.classifier.classify_with_confidence(
                concept.name + " " + concept.description
            )
            results.append(ConceptWithBloom(
                name=concept.name,
                description=concept.description,
                bloom_level=level,
                bloom_confidence=confidence
            ))

        return results
```

### Difficulty Ordering Validation

```python
def validate_bloom_progression(curriculum: List[Module]) -> float:
    """
    Validate that curriculum follows proper difficulty progression.
    Returns Spearman correlation between position and Bloom level.
    """
    positions = []
    bloom_levels = []

    pos = 0
    for module in curriculum:
        for concept in module.concepts:
            positions.append(pos)
            bloom_levels.append(concept.bloom_level)
            pos += 1

    # Calculate Spearman correlation
    correlation, p_value = spearmanr(positions, bloom_levels)

    return correlation  # Should be > 0.5 for good progression
```

### Bloom-Based Prerequisite Inference

```python
def infer_prerequisites_from_bloom(concepts: List[ConceptWithBloom]) -> List[Tuple[str, str]]:
    """
    Infer prerequisites based on Bloom levels.
    Higher Bloom level concepts depend on lower level foundational concepts.
    """
    prerequisites = []

    # Sort by Bloom level
    sorted_concepts = sorted(concepts, key=lambda c: c.bloom_level)

    # Lower level concepts are prerequisites for higher level ones
    for i, concept in enumerate(sorted_concepts):
        if concept.bloom_level >= 4:  # High-order thinking
            # Find related lower-level concepts
            for lower in sorted_concepts[:i]:
                if are_topically_related(lower, concept):
                    prerequisites.append((lower.name, concept.name))

    return prerequisites
```

## FET (Formal Education Taxonomy) Relationship

The PRD mentions FET alignment. FET extends Bloom's for formal education:

| Bloom Level | FET Category | Educational Goal |
|-------------|--------------|------------------|
| 1-2 (Remember, Understand) | Foundational | Basic knowledge acquisition |
| 3 (Apply) | Procedural | Skill development |
| 4 (Analyze) | Analytical | Critical thinking |
| 5-6 (Evaluate, Create) | Advanced | Innovation and judgment |

## Verb Lists by Level (Comprehensive)

### Level 1: Remember
```
cite, count, define, describe, draw, enumerate, identify,
index, indicate, label, list, match, meet, name, outline,
point, quote, read, recall, recite, recognize, record,
relate, repeat, reproduce, review, select, state, study,
tabulate, tell, trace, write
```

### Level 2: Understand
```
add, approximate, articulate, associate, characterize,
clarify, classify, compare, compute, contrast, convert,
defend, describe, detail, differentiate, discuss,
distinguish, elaborate, estimate, example, explain,
express, extend, extrapolate, factor, generalize, give,
infer, interact, interpolate, interpret, observe,
paraphrase, picture, predict, review, rewrite, subtract,
summarize, translate, visualize
```

### Level 3: Apply
```
acquire, adapt, allocate, alphabetize, apply, ascertain,
assign, attain, avoid, back up, calculate, capture,
change, classify, complete, compute, construct,
customize, demonstrate, depreciate, derive, determine,
develop, discover, draw, employ, examine, exercise,
experiment, explore, expose, express, factor, figure,
graph, handle, illustrate, implement, interconvert,
investigate, manipulate, modify, operate, personalize,
plot, practice, predict, prepare, price, process,
produce, project, provide, relate, round, sequence,
show, simulate, sketch, solve, subscribe, tabulate,
translate, use, write
```

### Level 4: Analyze
```
analyze, audit, blueprint, breadboard, break down,
characterize, classify, compare, confirm, contrast,
correlate, detect, diagram, differentiate, discriminate,
dissect, distinguish, document, ensure, examine,
experiment, explain, explore, figure, file, group,
identify, illustrate, infer, interrupt, inventory,
investigate, lay out, manage, maximize, minimize,
optimize, order, outline, point out, prioritize, proofread,
query, rearrange, relate, research, select, separate,
size up, subdivide, train, transform
```

### Level 5: Evaluate
```
appraise, argue, assess, attach, award, choose, compare,
conclude, contrast, convince, criticize, critique, decide,
defend, determine, disprove, dispute, editorialize,
estimate, evaluate, grade, influence, interpret, judge,
justify, measure, mediate, order, perceive, predict,
prioritize, probe, prove, rank, rate, recommend, release,
reframe, score, select, summarize, support, test, value,
validate, verify, weigh
```

### Level 6: Create
```
abstract, animate, arrange, assemble, budget, categorize,
code, combine, compile, compose, construct, cope, correspond,
create, cultivate, debug, depict, design, develop, devise,
dictate, enhance, explain, facilitate, format, formulate,
generate, handle, import, improve, incorporate, integrate,
interface, invent, lecture, make, model, modify, network,
organize, originate, overhaul, perform, plan, portray,
prepare, prescribe, produce, program, propose, publish,
rearrange, reconstruct, relate, reorganize, revise,
rewrite, role-play, specify, summarize, write
```

## References

1. Anderson, L. W., & Krathwohl, D. R. (2001). A Taxonomy for Learning, Teaching, and Assessing.
2. Bloom, B. S. (1956). Taxonomy of Educational Objectives: Handbook I: Cognitive Domain.
3. EDM 2022: "Automatic Classification of Learning Objectives Based on Bloom's Taxonomy"
4. [Cornell CTI - Bloom's Taxonomy](https://teaching.cornell.edu/resource/blooms-taxonomy)
5. [Iowa State CELT - Bloom's Taxonomy](https://celt.iastate.edu/prepare-and-teach/design-your-course/blooms-taxonomy/)
