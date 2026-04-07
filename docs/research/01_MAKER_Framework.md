# MAKER Framework Research Documentation

## Overview

MAKER (Maximal Agentic decomposition, first-to-ahead-by-K Error correction, and Red-flagging) is a framework for achieving zero-error performance in multi-step LLM tasks. It represents an implementation of the MDAP (Massively Decomposed Agentic Processes) paradigm.

## Source

- **Paper**: "Solving a Million-Step LLM Task with Zero Errors"
- **arXiv ID**: [2511.09030](https://arxiv.org/abs/2511.09030)
- **Author**: Elliot Meyerson (Cognizant AI Lab)
- **Published**: November 12, 2025
- **Blog**: [Cognizant AI Lab Blog](https://www.cognizant.com/us/en/ai-lab/blog/maker)

## Core Components

### 1. Maximal Agentic Decomposition (MAD)

The foundation of MAKER is extreme task decomposition:

- **Principle**: Break tasks into atomic subtasks where each agent handles exactly ONE step (m=1)
- **Rationale**: Limits context to minimal information needed for each step
- **Benefit**: Error propagation is contained within single steps, not compounded across multiple steps

```
Traditional Agent: [Step1 → Step2 → Step3 → Step4] = Error compounds
MAKER Agent: [Agent1] → [Agent2] → [Agent3] → [Agent4] = Errors isolated
```

### 2. K-Voting (First-to-ahead-by-K Error Correction)

A multi-agent voting mechanism derived from the "Gambler's Ruin" problem:

**How it works**:
1. Multiple agents independently attempt the same single step
2. Candidate actions are sampled until one action achieves K more votes than any other
3. Uses parallel LLM calls for efficiency

**Key Parameters**:
- `k`: Vote threshold - number of votes one answer must lead by
- Higher k = more reliability but higher cost
- Optimal k increases logarithmically with total task steps

**Example**:
```python
# Pseudocode for k-voting
def k_vote(task_step, k=3):
    votes = {}
    while True:
        response = llm.call(task_step)
        votes[response] = votes.get(response, 0) + 1

        # Check if any response leads by k
        if max(votes.values()) - sorted(votes.values())[-2] >= k:
            return max(votes, key=votes.get)
```

### 3. Red-Flagging (Strict Parser)

A heuristic for detecting likely logic errors:

**Observation**: When a model is about to make a logic error, it often:
- Makes syntax errors first
- Starts rambling or producing verbose output
- Exceeds expected token limits

**Implementation**:
- Strict format validation on every output
- Token limit enforcement
- Immediate discard and retry on any format violation

```python
def red_flag_check(response, expected_format, max_tokens):
    # Syntax validation
    if not matches_format(response, expected_format):
        return "RED_FLAG"

    # Length check
    if token_count(response) > max_tokens:
        return "RED_FLAG"

    return "VALID"
```

## Theoretical Foundation

### Scaling Properties

The MAKER framework exhibits favorable scaling characteristics:

| Metric | MAKER (m=1) | Traditional (m>1) |
|--------|-------------|-------------------|
| Required votes per step | O(log n) | O(1) |
| Total cost | O(n log n) | O(n) |
| Error probability | Decreases with k | Compounds with steps |
| Reliability scaling | Predictable | Exponential degradation |

### Probability Analysis

For a task with n steps and per-step error rate ε:

- **Traditional**: P(success) = (1-ε)^n → 0 as n → ∞
- **MAKER with k-voting**: P(success) ≈ 1 - n × P(wrong leads by k)

The k-voting mechanism ensures that as n grows, we can increase k logarithmically to maintain constant success probability.

## Experimental Results

### Towers of Hanoi Benchmark

MAKER was tested on the Towers of Hanoi puzzle with 20 disks:
- **Total steps required**: 1,048,575 (exactly 2^20 - 1)
- **Result**: Zero errors achieved
- **Claim**: First system to complete 1M+ LLM steps with zero errors

### Scaling Analysis

- Cost grows approximately linearly with steps (due to logarithmic k increase)
- Reliability can be maintained at arbitrary precision by adjusting k
- Framework is theoretically extensible to billions of steps

## Implementation Recommendations for PCVM

### Application to Concept Extraction

```python
class MAKERConceptExtractor:
    def __init__(self, k=3, max_retries=10):
        self.k = k
        self.max_retries = max_retries

    async def extract_concepts_atomic(self, chunk: str) -> List[Concept]:
        """Apply MAKER to atomic concept extraction."""
        votes = {}

        while True:
            # Single atomic extraction with strict format
            response = await self.llm.extract_single_concept(
                chunk,
                format_spec="JSON",
                max_tokens=200
            )

            # Red-flag check
            if not self.validate_format(response):
                continue

            # Vote counting
            concept_key = self.canonicalize(response)
            votes[concept_key] = votes.get(concept_key, 0) + 1

            # Check k-voting criterion
            if self.has_winner(votes, self.k):
                return self.finalize(max(votes, key=votes.get))
```

### Application to Prerequisite Detection

```python
class MAKERPrerequisiteDetector:
    def detect_prerequisite(self, concept_a: str, concept_b: str) -> bool:
        """Use k-voting for prerequisite relationship detection."""
        votes = {"prerequisite": 0, "not_prerequisite": 0}

        while True:
            judgment = await self.llm.judge_prerequisite(
                concept_a,
                concept_b,
                format="binary"
            )

            if not self.validate_binary(judgment):
                continue  # Red-flag

            votes[judgment] += 1

            # First to lead by k wins
            diff = abs(votes["prerequisite"] - votes["not_prerequisite"])
            if diff >= self.k:
                return votes["prerequisite"] > votes["not_prerequisite"]
```

## Temperature Management

For MAKER in PCVM:

| Phase | First Vote | Subsequent Votes |
|-------|------------|------------------|
| Concept Extraction | 0.7 | 0.3 |
| Hierarchy Detection | 0.5 | 0.2 |
| Prerequisite Judgment | 0.3 | 0.1 |

**Rationale**: Lower temperature for subsequent votes increases likelihood of agreement on correct answer while maintaining some exploration on first vote.

## Cost Optimization Strategies

1. **Batched Parallel Voting**: Run multiple votes simultaneously
2. **Early Termination**: Stop as soon as k-lead is achieved
3. **Cached Canonicalization**: Reuse normalized forms for vote comparison
4. **Adaptive k**: Lower k for lower-risk steps
5. **Fallback to Simple Majority**: For non-critical decisions

## Integration with PCVM Pipeline

```
Document → Chunks → [MAKER Concept Extraction] → Raw Concepts
                            ↓
                    [MAKER Entity Resolution]
                            ↓
                    [MAKER Hierarchy Detection]
                            ↓
                    [MAKER Prerequisite Detection]
                            ↓
                    Validated Knowledge Graph
```

## References

1. Meyerson, E. (2025). "Solving a Million-Step LLM Task with Zero Errors." arXiv:2511.09030
2. [Cognizant AI Lab MAKER Blog Post](https://www.cognizant.com/us/en/ai-lab/blog/maker)
3. [MAKER Implementation Analysis](https://sanj.dev/post/2025-11-20-maker-framework)
4. Related: Multi-Agent Voting and Consensus in LLMs (ACL 2025)
