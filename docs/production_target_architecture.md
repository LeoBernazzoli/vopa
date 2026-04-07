# Production Target Architecture

## Scope

This is the real scope:

- the system must become production-grade
- Friday is a delivery checkpoint, not the architectural target
- the demo must be a slice of the production direction, not a parallel shortcut

So the correct question is not:

- "what is the smallest thing we can fake by Friday?"

The correct question is:

- "what architecture gets us to production, while still allowing a solid milestone this week?"

## Core Principles

1. `V15 complete` should own domain intelligence.
2. `backend/` should be the product application layer.
3. `LangChain` should be the orchestration and tool-calling layer, not the knowledge layer.
4. `GraphRAG/FalkorDB` should remain part of retrieval.
5. `SCORM` and `PPTX` must be first-class outputs, not side exports.
6. `Editing` must become server-owned and structured.

## Final Architecture

### 1. Domain Core: V15 complete

V15 should be the production domain engine for:

- ingestion
- CKB construction
- scope resolution
- module clustering
- blueprint generation
- skeleton generation
- assessment generation
- package assembly
- selective regeneration
- review state machine
- SCORM / slide exporters

Why:

- this is where the strongest instructional logic already exists
- this is the richest knowledge-first architecture in the repo
- this is closer to a production content engine than the ad hoc backend generation path

### 2. Product Application Layer: current backend

The FastAPI backend should remain the production application layer for:

- auth
- users / orgs / projects
- documents
- chat sessions
- material records
- jobs / SSE / progress
- export lifecycle
- editor API

Why:

- this is already the real product shell
- replacing it would create another system instead of finishing one

### 3. Agent Runtime: LangChain

LangChain should be introduced as the runtime orchestration layer for:

- tool calling
- intent routing
- editor actions
- retrieval composition
- future agent expansion

LangChain should not replace:

- V15 generation logic
- FalkorDB serving graph
- GraphRAG retrieval logic

Why:

- LangChain is good at orchestration
- it is not the source of your pedagogy or graph quality

### 4. Retrieval Layer: hybrid

Production retrieval should be a hybrid of:

- V15 / CKB-derived knowledge
- FalkorDB serving graph
- GraphRAG semantic query
- source chunks
- image evidence
- module-local editing context

This means retrieval is not a single call.
It is a set of capabilities.

## Canonical Data Model

Production should converge around three canonical objects.

### A. `Knowledge Canonical Form`

This is the knowledge object used to reason about source material.

Target owner:

- V15 CKB

Contents:

- entities
- relations
- provenance
- chunks
- hierarchy
- validation / ontology metadata

Serving projection:

- FalkorDB graph
- GraphRAG-facing graph
- project retrieval APIs

### B. `Course Canonical Form`

This is the pedagogical object used to generate, review, edit, and export learning material.

Target owner:

- V15 runtime package / course package

Contents:

- metadata
- modules
- objectives
- beats / skeleton
- assessments
- generation metadata
- review metadata

This must become the real source for:

- SCORM export
- PPTX export
- review workflow
- structured edits

### C. `Editor Canonical Form`

This is the UI-facing object used for rich editing.

Target owner:

- backend material module payload derived from Course Canonical Form

Important rule:

- it must be derived from the course package
- it must round-trip back to the course package or a structurally compatible edit operation

This is where the current system is weakest.

## Required Architectural Direction per Phase

## 1. Upload and ingestion

### Production target

Upload should create:

1. stored raw document
2. V15 CKB ingestion result
3. persisted CKB/store entry
4. serving graph projection in FalkorDB
5. project-visible retrieval metadata

### Correct architecture

- backend owns upload and job lifecycle
- V15 ingestion service owns extraction quality
- backend persists serving projections for runtime retrieval

### What must change

- current ingestion cannot remain only a reduced serving-oriented transfer path
- the full V15 ingestion artifacts need to be persisted as production knowledge assets
- serving graph should become a projection of richer knowledge, not the only durable runtime truth

## 2. Configuration and generation

### Production target

The user conversation should configure a real generation request against the V15 course engine.

### Correct architecture

- LangChain planner/orchestrator handles conversation and tools
- backend stores session/material/project state
- V15 generation service produces:
  - blueprint
  - package
  - exports

### What must change

- current `backend/services/content_generator.py` should stop being the long-term primary generation engine
- it can survive as transitional code, but V15 complete should become the true course engine

## 3. Editing

This is the most important architectural problem.

### Production target

Editing must operate on structured course objects, not on prompt-compressed HTML summaries.

### Correct architecture

The production edit flow should be:

1. user asks for an edit
2. LangChain agent inspects context via tools
3. backend loads real module/package context
4. edit is translated into:
   - structured V15 edit operation where possible
   - scoped regeneration where needed
   - controlled block/content patch only when truly local
5. updated canonical course state is persisted
6. editor view is regenerated from canonical state

### What must change

- frontend must stop being the true executor of agent edits
- backend must own edit execution
- editor context must be loaded server-side from material/module/package IDs
- the current `document_context` string should become a temporary compatibility field, not the main contract

### Final rule

If an edit cannot survive:

- save
- reload
- SCORM export
- PPTX export

then it is not a production edit.

## SCORM and PPTX

These must be treated as first-class targets in the architecture.

### SCORM

Production expectation:

- generated content structure must map reliably to SCO/module pages
- assessments must survive export coherently
- edited content must remain SCORM-safe after round-trip

Best owner:

- V15 package + exporter layer

### PPTX

Production expectation:

- presentation-oriented materials should export from structured content, not just flattened markdown
- notes, hierarchy, and pacing should survive reasonably

Best owner:

- V15 package + slide exporter layer

### Consequence

If SCORM and PPTX are strategic, the canonical course object must be strong enough to feed them directly.
That pushes the architecture toward V15 package centrality.

## LangChain Role in the Production System

LangChain should sit above the domain system.

### Good uses

- planner/router
- editor agent
- tool calling
- retrieval composition
- future human-in-the-loop workflows

### Bad uses

- replacing V15 package logic
- pretending retrieval quality comes from LangChain itself
- becoming a second knowledge model

## Recommended Production Tool Set

LangChain tools should wrap real backend/domain services.

### Retrieval tools

- `get_project_entities(project_id, filters)`
- `get_project_relations(project_id, filters)`
- `get_source_chunks(project_id, entity_ids=None, chunk_ids=None)`
- `get_image_evidence(project_id, entity_ids=None)`
- `ask_graph_semantically(project_id, question)`
- `get_course_package(material_id)`
- `get_module_context(material_id, module_id)`
- `get_section_context(material_id, module_id, locator)`

### Action tools

- `generate_course(material_id, config_ref)`
- `regenerate_module(material_id, module_id)`
- `apply_structured_edit(material_id, edit_operation)`
- `rewrite_section(material_id, module_id, locator, instructions)`
- `add_block(material_id, module_id, after_locator, block_spec)`
- `export_material(material_id, format)`

## Transitional Architecture

We do not need to reach the final architecture in one step.
But every step should move toward it.

### Phase A

- keep backend shell
- keep current ingestion/job/project flow
- introduce LangChain for editor/tool orchestration
- formalize backend tools

### Phase B

- route generation requests through V15 GenerationService
- persist generated package artifacts
- derive material/module records from package

### Phase C

- route structured edits through V15 edit/regeneration path
- keep local block edits only as compatible leaf operations

### Phase D

- make export read from canonical package state
- use backend material state as a projection/cache, not the only source

## Hard Truths

These are the decisions production architecture forces:

1. You cannot have production SCORM/PPTX quality with a weak canonical course object.
2. You cannot have serious agentic editing while the frontend is still the true action executor.
3. You cannot have production retrieval while the serving graph is treated as the only knowledge truth.
4. You should not ask LangChain to replace domain architecture; it should orchestrate it.

## Final Recommendation

The production architecture should be:

- `V15 complete` as the domain core
- `backend/` as the product application layer
- `LangChain` as the orchestration and tool-calling runtime
- `FalkorDB + GraphRAG` as the serving retrieval projection
- `SCORM` and `PPTX` as first-class outputs driven from canonical package state
- `editing` redesigned around server-owned structured operations

That is the path that makes the system both demoable now and correct later.
