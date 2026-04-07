# Quality Result Definition

## Purpose

This document defines what "high-quality result" means for VOPA.

Without this definition, architecture decisions stay vague:

- we do not know what the system is optimizing for
- we cannot decide whether V15, backend, LangChain, or exports are "better"
- we cannot say if a feature is production-ready

The definition below is not just about copy quality.
It covers the full system:

1. source understanding
2. retrieval quality
3. course generation quality
4. editing quality
5. export quality

## Core Definition

A high-quality VOPA result is a generated and editable learning asset that is:

- grounded in the uploaded source material
- pedagogically correct for the target audience and format
- structurally coherent end-to-end
- editable without breaking canonical state
- exportable to target formats without semantic loss or obvious defects

If one of these five properties is missing, the result is not high-quality.

## Quality Dimensions

## 1. Knowledge Quality

This is the quality of what the system understood from the uploaded documents.

### A good knowledge result means:

- key entities are extracted
- relations are meaningful and evidence-linked
- source chunks remain traceable
- provenance is preserved enough to ground generation
- the project knowledge view works across all selected documents

### Minimum standard

- no major concept used in generation should be unsupported by the source corpus
- relations used for structure/generation must have evidence
- retrieval must be project-wide, not "first document that answered"

### Strong result

- the system can explain:
  - which entities it extracted
  - why they matter
  - which relations connect them
  - where in the source material the evidence comes from

### Failure modes

- hallucinated entities
- weak or missing evidence on relations
- later documents ignored in multi-document projects
- source grounding too broad or too lossy

## 2. Retrieval Quality

Retrieval quality is not the same thing as "the model answered nicely".

It means the system can retrieve the right evidence for the right task.

### A good retrieval result means:

- planning gets entity/relation structure
- generation gets chunk evidence and semantic context
- editing gets exact local module/section context
- image-rich documents can contribute visual evidence when relevant

### Retrieval must answer these four questions well:

1. What concepts matter?
2. How are they connected?
3. What source evidence supports them?
4. What exact context is relevant to this user action?

### Minimum standard

- retrieval must combine:
  - entity inventory
  - relation evidence
  - source chunks
  - semantic graph querying
- editing retrieval must operate on real module state, not only on prompt summaries

### Strong result

- the same user request yields consistent evidence in:
  - chat
  - structure proposal
  - generation
  - editing

### Failure modes

- good answers with wrong grounding
- correct local edit with wrong global context
- chat and generation using different knowledge views

## 3. Course Generation Quality

This is the core content quality of the generated learning material.

The repo already implies two quality layers:

- `backend/services/quality_validator.py` uses 7 dimensions
- `src/vopa/v14/generation/skeleton_validator.py` uses structural validation plus a 0-100 package score

We should unify those into one production definition.

### Generation quality means all of the following:

### 3.1 Accuracy

- no unsupported claims
- no hallucinated examples presented as source truth
- definitions and explanations must stay consistent with source knowledge

### 3.2 Completeness

- assigned concepts are actually covered
- important prerequisites are not skipped
- the material is not just fluent; it covers the requested scope

### 3.3 Pedagogical correctness

- the structure matches the intended learning objective
- Bloom level is appropriate
- the module has a real instructional flow
- practice and assessment match the actual teaching content

### 3.4 Coherence

- modules flow logically
- sections do not contradict each other
- transitions make sense
- no sudden topic jumps

### 3.5 Grounding

- examples, explanations, and claims are anchored to source concepts/chunks
- the material can be traced back to source evidence

### 3.6 Readability

- style matches audience and format
- the content is clear, not just "correct"
- sentence structure and density fit the target learner

### 3.7 Engagement

- the course is not dead copy
- there are hooks, examples, scenarios, useful framing, and practical relevance

### 3.8 Assessment alignment

- checks test what was actually taught
- question type matches Bloom target
- open-ended questions include real rubric criteria when needed

## Structural quality requirements

A result is not high-quality if it fails structural integrity.

Structural failures include:

- missing module titles
- missing objectives
- empty beats
- orphan objectives
- no real teaching beat
- placeholder content

These are hard blockers even if the copy reads well.

## Proposed scoring model

We should define generation quality at two levels.

### Module-level rubric

Use the 7 backend dimensions:

- accuracy
- completeness
- pedagogical_soundness
- readability
- coherence
- engagement
- assessment_alignment

### Package-level rubric

Use the V15 structural dimensions:

- coverage
- coherence
- diversity
- progression
- grounding

### Pass thresholds

These thresholds align with what already exists in code and docs:

- module overall score: `>= 0.70`
- no critical module dimension below `0.50`
- package validator verdict: `PASS`
- no blocking structural violations
- no placeholder content in publishable output

### Strong production target

- module overall score: `>= 0.80`
- accuracy and completeness: `>= 0.85`
- package score: `>= 80/100`
- no repair loop needed, or final repaired version still `PASS`

## 4. Editing Quality

Editing quality is where many systems fail.

For VOPA, an edit is high-quality only if it satisfies all of these:

### 4.1 Correctness of intent handling

- the system understands what the user asked to change
- it applies the change in the right place
- it does not alter unrelated content silently

### 4.2 Canonical consistency

- the edited result becomes canonical server state
- the result survives:
  - save
  - reload
  - export

### 4.3 Scope control

- local edits stay local when appropriate
- broad edits regenerate only what is actually impacted

### 4.4 Reviewability

- edits are versioned
- changes can be inspected, approved, rejected, or restored

### 4.5 Format safety

- an edit that looks correct in the studio must not break SCORM or PPTX export

## Production rule for editing

If an edit works in preview but fails after reload or export, it is not a quality edit.

## 5. Export Quality

Export quality is not secondary.
For your product it is part of the result.

## 5.1 SCORM quality

SCORM is high-quality if:

- the package is valid
- the manifest is correct
- all resources resolve
- module navigation works
- assessments behave coherently
- exported pages reflect the canonical course state

### Minimum standard

- package passes SCORM validator
- package launches in LMS
- no missing assets
- no broken internal links

### Strong result

- SCORM package preserves learning structure clearly
- quiz and progress behavior are coherent
- edited content is reflected faithfully in export

## 5.2 PPTX quality

PPTX is high-quality if:

- slide structure reflects the pedagogical structure
- titles, bullets, and notes are coherent
- content density is appropriate for presentation
- exported deck preserves the intended message, not just the raw text

### Minimum standard

- no broken deck
- no obvious truncation or malformed slide structure
- slide order is coherent

### Strong result

- deck feels presentation-native, not just markdown split into slides
- notes and slide pacing reflect teaching intent

## 6. System Quality

A result can be good in isolation and still fail as a product result.

System quality means:

- reproducibility
- observability
- explainability
- safe failure modes

### Minimum standard

- every generation/edit/export has traceable metadata
- failures are visible
- state is recoverable
- long-running steps stream progress

### Strong result

- the system can explain:
  - what it did
  - which knowledge it used
  - why it edited or regenerated a section
  - why export succeeded or failed

## Production-Ready Result: final definition

A result is production-ready only if it passes all five gates:

1. `Knowledge gate`
   - grounded, evidence-linked, multi-document aware

2. `Generation gate`
   - pedagogically correct, complete, coherent, structurally valid

3. `Editing gate`
   - canonical, versioned, scoped, export-safe

4. `Export gate`
   - SCORM/PPTX valid and faithful to canonical state

5. `System gate`
   - observable, reproducible, recoverable

If one gate fails, the system may still be useful for experimentation, but not production-grade.

## Recommended quality targets

For internal decision-making, use this shorthand:

### Bronze

- useful
- plausible
- demo-safe
- not yet production

### Silver

- stable
- mostly grounded
- export-safe on main paths
- limited production readiness

### Gold

- grounded
- pedagogically strong
- structurally validated
- edit-safe
- SCORM/PPTX reliable
- production-ready

## Final shorthand

When we say "quality result", we should mean this:

- source-true
- pedagogically right
- structurally valid
- editable without drift
- export-faithful

That is the standard the architecture must serve.
